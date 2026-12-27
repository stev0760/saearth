# Development plan

Written 2026-11-28; revised through 2026-12-26. This is the one place that says what is
being worked on, in what order, and what is not to be touched. If work is not on this page,
it does not start without the owner's word. `docs/STATUS.md` records what works and
every decision; `docs/research/gameplay-loop-plan.md` holds the agreed gameplay design;
`docs/spikes/` holds what was run and seen.

## What this is for (owner, 2026-11-28)

"Choose your own GTA": a sandbox creation tool, not one hand-made story. Generation
gives any place a playable world with things to do out of the box. Three kinds of user:
someone with the tool and some creativity; someone who adds their own AI assistant for
polish and specific wishes, which is what the MCP functions are for; and modders who
already know what they are doing and build larger hand-crafted mods on top. Because the
content is generated, the player must always have something to do, even if it is the
same loop of scripted work with some randomisation.

## Now

### First story playthrough (owner, 2026-12-26)

Keep the opening and let the player take their chosen region back from the Ballas.
Keep side chains optional. Prioritize progression, repeatable work, payouts and
continuity across builds. The [implementation and playtest guide](story-continuity.md)
covers the unreleased changes. Next up is a review and a later Lock Haven playthrough
before expanding scripted events or revisiting procedural scenery. The gap counts
below describe the December 15 baseline.

Done on 2026-12-26, offline only (branch `story-review`, not pushed, nothing run in
game): the review (`spikes/113`), then, on the owner's word "just build ... things ...
that were already planned and documented", steps 2, 6 and the first half of step 3 of
the order of work below (shop variety, machines, food carts, the economy block moved),
the open items of 2026-12-12 that needed no decision, and the defects the review left
(`spikes/114`). Question 1 below is answered (owner, that evening, on the spread by distance:
"reasonable"), as are four defaults of the review (`spikes/113`); question 3 is still
his and nothing was built for it. Also built that
day: gyms (step 5) and the script walker reading every stock script (needed before any
mod garage; `docs/research/mod-shop-script.md`). Next is the Lock Haven playthrough, which now has more to look at; the
lists are at the end of both spike notes.

### How many gaps are left, and what "complete" could mean (2026-12-15)

On the owner's word ("figure out how many gaps we still have and get that all documented
in the plan"), four read-only audits were made on 2026-12-15: world generation, story and
play, the tool and engine, and the base game's features. Nothing was built or run in game.
Their rows are merged in `docs/gap-register.md`: 222 gaps, 164 open, 32 partly done, 26
unclear; 96 small, 82 medium, 43 large, 1 not sizeable yet. The base-game claims behind
the TD rows were then checked by reading the game's scripts and exe (not tested in game);
where the check corrected the first reading, the rows follow the check.

#### A definition of complete (a proposal for the owner to edit, not a decision; he has
#### not yet read it)

The owner's aim: a place turned into a playable San Andreas sandbox with things to do,
edits that do not cost hours, and saves that survive. Each id is a register row.

**1.0 needs (51).** Things to do, mod garages first because he marked them "Also, more
importantly!" ("Mod shops. This really gives something to do. And would flesh out the
game more."): TD-1 to TD-3; gyms ("gyms are currently not working at all yet"): TD-4 to
TD-6; barbers and tattoo parlors ("different offerings for styles, different workers,
and different interiors"): TD-7, TD-8, with Ammu-Nation beside them (TD-9); Sprunk
machines, hot dog stands, working convenience stores: TD-11 to TD-13. Story proved end to
end: ST-5, ST-6, ST-10, ST-13, ST-14, ST-20, ST-22. Saves: EC-1, EC-2, EC-6, EC-15,
AP-1. Edits: BS-1, BS-4, BS-7, AP-2, AP-11. Sharing (rule 3): AP-12, AP-17, ER-15. A
release a stranger can install and update: ER-9 to ER-11, ER-13 to ER-17. World: WG-18,
WG-26, WG-31, WG-40, WG-44, WG-72, WG-92. Records: DO-1 to DO-5.

**After 1.0 (159).** TD-10, TD-14 to TD-21; ST-1 to ST-4, ST-7 to ST-9, ST-11, ST-12,
ST-15 to ST-19, ST-21, ST-23 to ST-28; EC-3 to EC-5, EC-7 to EC-14, EC-16 to EC-18; WG-1
to WG-4, WG-6 to WG-10, WG-12 to WG-17, WG-19, WG-20, WG-22 to WG-25, WG-27 to WG-30,
WG-32 to WG-39, WG-41 to WG-43, WG-45 to WG-71, WG-73 to WG-91, WG-93 to WG-100; AP-3 to
AP-8, AP-13 to AP-16, AP-18; BS-2, BS-3, BS-5, BS-6; ER-1 to ER-8; DO-6, DO-7.

**Not planned unless the owner asks (12).** ST-29 to ST-31 (police lettering,
girlfriends, co-op); EC-19, EC-20 (mansion room, driveways); WG-5 (other box sizes),
WG-11 (quays), WG-21 (road tunnels), WG-101 (hitching, parked unless it returns); AP-9,
AP-10 (card grid, the "how well will this place play" report); ER-12 (the app on Linux).

Judgment calls, and what would move them:
- WG-18, WG-26 (traffic in narrow streets): in 1.0 because they touch every old town; he
  parked them ("I need to spend more time surveying different maps").
- BS-1 (rebuild step 3): in 1.0 only because he agreed to it. Edits already take about
  35 to 150 s and road edits minutes, so "edits that do not cost hours" is met without it.
- Biomes and locales (WG-88, WG-89): after 1.0. "It may be worth spending more time on
  biomes and locales, since that's a lot of open work"; naming rows moves them.
- Car parks (WG-1), builds per region (BS-2): after 1.0 because he deferred them. The
  save upgrader (EC-1) is in 1.0 on "I don't want to lose saves after upgrades happen".
- TD-10, TD-14, TD-15, TD-17 (range, arcade, pool, casino) lead "after 1.0"; "The entire
  game has things like this and we are not leveraging it at all" could pull them in.

#### Order of work proposed for the next sessions

One sitting of testing each; light work first. Mod garages stay the owner's first
feature, but they are no longer a light first step. Verified by reading the game's
scripts and exe (not tested in game): the stock mod-shop script holds the stock garage
points, so a copy with them rewritten at build time is unavoidable (question 3); how the
game would load that copy is untested; the script's globals overlap the tool's economy
block, which must move first; one map can have at most 3 ordinary, 1 lowrider and 1
street-racer garage. So the cheap confirmed items come first, and mod garages follow as
soon as question 3 is answered.

1. **Records.** Register and this section tracked; "Records to correct" worked through
   (items 4 and 8 wait on questions 33 and 45); old "Decisions waiting" replaced. DO-1 to
   DO-4. No game.
2. **Shops differ; machines work.** Barber, tattoo and Ammu-Nation variants (styles,
   worker, room) spread by a fixed rule (a small engine change); Sprunk, candy and gym
   machines registered, with the globals the gym brains write reserved. TD-7 to TD-9,
   TD-12, TD-5. In game: one shop of each variant on Lock Haven; a street machine; a gym
   machine.
3. **The first mod garage.** The economy block moved; one ordinary-car garage with a
   patched copy of the mod-shop script, testing how the game loads it. TD-3, TD-2, part
   of TD-1. In game: the door opens only for an ordinary car; a part bought; out again;
   house income and the job board still work. If question 3 is "no", gyms come here.
4. **Mod garages, all kinds.** Up to 3 ordinary, 1 lowrider, 1 street racer. TD-1. In
   game: a car of each kind; a wrong car refused.
   Steps 2 to 5 and the carts of step 6 were built on 2026-12-26 and seen in game the
   same day on Lock Haven (`spikes/115`): the shop variants, a vending machine, a cart,
   the three mod-garage kinds with a part bought and a wrong car refused, both gym
   instructors, the bike and the bench. Still open from these steps: save and load at
   a mod garage, the third gym room, a fighting style used outside.
   Owner's rulings that evening: three gyms on every map with the places for them
   ("Force three"; gym `min=3`, not yet built or seen); the Loco Low Co bay stays as it
   is ("fine as is. The stock building is a home garage"); the default mod-garage kind
   order stays ("Yeah that works").
5. **Gyms.** The GYM thread and three fighting-style missions; all three rooms. TD-4,
   TD-6. In game: train at each, use the style outside.
6. **Street food and 24/7s.** Food carts placed by rule (one registration); 24/7s as
   question 2 decides. TD-13, TD-11 (TD-14 if arcades are in). In game: buy from a cart.
7. **Proof run and saves design.** A whole story chain on Lock Haven; the list of what a
   save holds that a rebuild moves (on paper). ST-5, ST-6, ST-10, EC-6, EC-1.

Then, by his choice: a locale or biome row (WG-88 to WG-90), BS-1, ER-9 to ER-17.

#### Decisions waiting on the owner

The three gap audits list 55. Merged, 41 remain (4 to 44); new: 1 to 3 from the base-game
inventory and its check, 45 from the records list. Dropped as answered: buildings in the street and
cars at corners (parked until his survey); builds per region (deferred); locales or
features first (mod shops "more importantly"; the locale order stays as 27); whether
variety, gyms and more base-game features are wanted (yes). Moved to housekeeping:
worktrees and history bundles. Car parks and the save upgrader stay: deferred "after the
speed work", which has shipped, though his wish for light work argues against them now.

Things to do
1. (answered 2026-12-26: by distance, "reasonable") Shop variants over one map: by
   district, by distance, or a rotation?
2. (shapes steps 3, 6) 24/7s sell nothing in stock: machines only, or counter buying too?
3. (blocks steps 3 and 4) May the tool write a patched copy of the mod-shop script,
   derived from the user's own game file, into the work copy (as a loose file for
   ModLoader or by the plugin in memory)? And how many of each kind, within 3 + 1 + 1?
   Answered 2026-12-26: yes ("yes do the mod garage patch. I think mod garage and pay n
   spray can more or less take the same businesses. remember there are multiple types
   of mod garages though"). The Sanny command names in the opcode table stay
   ("probably keep the opcode names").
4. The casino: per-map choice, placing by hand, dice icon; when?
5. Which stock side activities, schools and bar uses are wanted, and when?

Story and missions
6. Difficulty: when to tune; is the six-row rise fine until then?
7. Generator 5's pays, finale reward, row-3 wanted level, board jobs, four icons: keep?
8. When the next contact opens: one_left, after_first or after_last?
9. Pause-map legend: stock words, or override the stock text keys?
10. The contact icon table, or new letters?
11. The one kept base-game line; his own pass on the rewritten text.
12. What the ending is, and whether anything unlocks after it.
13. Next template (terrain kinds, steal a car, an assault); race opponents?
14. The gang-war guard as default; rural gang slots?
15. Girlfriends, co-op, police lettering: any for a near release?

Economy, saves and progression
16. Save upgrader: go ahead now; how much instability is acceptable?
17. Should a shop pick, a building look or a text edit keep saves?
18. Errand pay, house income rate, the starter house paying.
19. Icons of the betting shop and the job board.
20. Collectible reward weapons; hidden vehicles first; replace lost stunt jumps?

World generation
21. Car parks: resume now?
22. Water limits (wider handover or a plugin); the channel frame-rate cost.
23. Filter building roofs out of the ground on every map?
24. Concrete foundations on US maps.
25. Bottom clouds from a plane; the weather table for wet coasts.
26. Quays, road tunnels, life on the water: in scope, and the first step?
27. Which locale or biome row next, its test place, the shopping-center order.
28. Houses on residential land with none mapped?
29. Street-furniture budgets on dense maps.
30. A "local mix" of people and cars per locale?
31. The zone-name fold table; names made again for old maps?
32. Road signs: split the British Isles locale; Norway and Finland lines.
33. What `tested=` means (and so the app label).
34. Which map-edge guards to offer.
35. Larger than 6 x 6 km: when to research; smaller boxes wanted?
36. Small rules: highway-speed numbers, pass-through joining, commercial-only roads,
    a traffic-speed setting, the fuel-sign default, the cemetery guard order.

The app, the modder path, release
37. Show and free a map's stored work (about 2.5 GB)?
38. Which hand edits belong in the app; how far placement and own textures go.
39. When and where the modder test runs; compare builds for assistants?
40. The gang editor: easier to find?
41. A recipe format version; the bundle for sharing recipes plus edits.
42. Linux for the app; a stable assistant-connection path; an update notice.
43. Elevation license note; code signing; a stated memory minimum.
44. Scheduled network tests; a synthetic build test in CI; the site report or its stubs.

Records
45. Was the lift of the dense-city test rule (2026-12-13) for that night only?

Blocking the first two milestones: questions 33 and 45 hold two records items in step 1;
question 1 blocks step 2. Question 3 blocks the mod garages (steps 3 and 4).

#### Housekeeping (proposals; each needs the owner's word)

- Archive the dated record sections of `docs/STATUS.md` (about three quarters of it) and
  of this file; the tool audit's section 5 lists which. Fill the spike index (50 rows for
  110 spikes).
- Remove stale agent worktrees and branches (37 and 33), keeping the car-park worktree
  and branch (commit 20280b0): deferred, not dropped. Decide on the two local history
  bundles; confirm or retire decisions 0003, 0007 and 0017.

### Generator 40 and what the owner wants next (2026-12-15)

The curb fix of spike 112 is merged as generator 40 on the owner's word. Not pushed.
Cochem and Cork were built and measured on the branch; only Bellefonte was run in game.

Left open by that work, and not to be worked on yet (owner: "I don't know if I want to
work on that just yet. I need to spend more time surveying different maps"):

- Cars cut the corner at junctions of narrow streets and stop on the name-sign post
  or the curb. It is in the known issues. Ideas, untested: name signs further back
  from the corner, a corner radius, car paths through crosswalk points as one link.
- Buildings in the street: shift the road up to 1 m, then clip the building slightly;
  one-way conversion is rejected by the owner; narrower lanes through the plugin is
  its own later experiment.
- The grass patch where a wide sidewalk meets a narrow one; where 20 name signs on
  one test map went.

The owner is weighing two directions and has not chosen: more work on biomes and
locales, or bringing in more of the base game's things to do (vending machines, food
stands, working convenience stores, more variety in barbers and tattoo parlors). He
asked for light work for now, to save usage and leave him time to test.

His word on barbers and tattoo parlors (2026-12-15): variety is not only the room. In
the base game each shop has its own styles on offer, its own worker and its own
interior, spread out so that another city gives the player something different. Read
in the door table that day, not tested: every barber links to the one marker `BARBERS`
and every tattoo parlor to `TATTOO`, though the shop rule already knows `BARBER2`,
`BARBER3`, `TATTO2` and `TATTO3`; so all of a map's barbers are the same shop today.


2026-12-15: 0.9.0 (generator 39) is tagged and pushed for a CI pre-release, the owner:
"either 0.9.0 or 0.9.1", then "0.9.0 it is, go ahead" and "publish it as a pre-release
once CI passes". It holds the speed work; its record, the build times and what is left are in "The speed work is
0.9.0" below (the last paragraphs are the newest). The owner played a generator 39
build that day ("bellefonte is great. this is really coming together"). Waiting on him: his reports on streets and paths
in tight alleys; the open rulings of spike 104 (rewards, icons, lines from the base
game). Deferred by him: builds per region or per building, car parks, the save
upgrader. Agreed and not started: step 3 of "Rebuilding only what an edit touches".
Not verified: the changed CI and release workflows before this tag (it is their first
run), the native module on Linux outside CI, a build stopped from the app while worker processes run, the package step since
the worker pools. The entries below are the record of earlier days, newest first.

Evening of 2026-12-06: the first Mediterranean mountain village (owner: "Try to make
Georgitsi, Greece"; "We had not done the Mediterranean mountain class yet"; "Do some
research on the region to build general rules for architecture and landscape etc to fix
the remaining issues"; "Good idea with the foundation specific look"). Built at generator
34 and seen in game on Georgitsi and Lock Haven (`docs/spikes/100`), released as 0.8.6 on
his word ("Yes fix this issue and release"): the water fix, the one-storey walk-out over
a foundation, Greek zone names, the clouds over mountain roads (his spike 94 rule
extended: "Good!"), the `upland` wall sets and the `forest zone` belts. His call after
playing: the concrete foundations on the US maps ("I will have to see how it looks").
The Pay 'n' Spray with the 0.25 m door step (the one high finding) works: he drove in
on 0.8.6 ("pay n spray works"). Open on Georgitsi: one fuel station not built; a 441 m2 village building typed as a four-storey apartment block;
the plane tree in the square, olive groves, a stone ground floor under a plastered upper
floor, slate roofs; the generated fir and pine look alike. His assistant connection
was set to the unpacked 0.8.6 folder in `dist/` on his word the same evening ("point the
mcp at 0.8.6 for me"; connected).

2026-12-06: shopping centres, procedural first (owner: "We need a shopping center class
building that can be added to the procedural generation ... But procedural first, so I
know what the baseline is"; "bring it back to an America focus now (and generic)").
Built at generator 33, seen in game on Lock Haven and Rural Test in the test copy
(`docs/spikes/99`), released as 0.8.5 on his word ("Commit and release this. It looks
good."; published as a pre-release that day, the zip's engine started first: version
0.8.5, an assistant's handshake answered, 98 tools): the classes `bigbox` and `plaza` by a rule in the four US
presets, fronts on the car park, block walls, sliding doors under raised entrance
sections, plaza units under a covered walk, stores standing on the car park's level,
their name on the entrance section. Also from his notes that day: a Pay 'n' Spray in a
shopping centre goes onto an end or back wall by its own shop, never at a store's door
("hilarious and broken"); SubUrban and Didier Sachs fronts take the game's own signs.
Next, as he left it: the assistant (MCP) pass on Rural Test, the supercenter and its
plazas made to look like their real counterparts from real pictures ("as long as our
algorithm does a good job with that it's fine"); this is goal A below. Not done (spike
99, last section): the elevation data's roof bump under big buildings (a terrain change
for every map, his call). To do: the class in the other locales (candidate "a look for
shopping centres", below).

Afternoon of 2026-12-05, after the owner played Jinka on 0.8.3 ("we may as well build
that biome and locale now!"): the tropical-savanna biome (BL-11) and the East Africa
locale (BL-10), and four safe-house garage rules for every map, built at generator 32
and seen in game on Jinka (`docs/spikes/98`); released as 0.8.4 on his word ("Yes push
and tag the release as before"; published as a pre-release that day, the zip's engine
started first: version 0.8.4, an assistant's handshake answered), the look his to
judge. Open from it:
a hut in the yard can still cost a house its garage (3 of 7 on Jinka; a fix was tried
offline only). Nothing else is in work; usage was at its limit for the day.

Earlier on 2026-12-05: nothing was in work at the end of the morning. Everything below is done, pushed and
released as 0.8.3 (generator 31: the left-hand fix, the highway-speed rule, the
Mediterranean and southern African looks; owner, 2026-12-05: "Push and then release
this exe same as the others"; tagged `v0.8.3` and published as a pre-release that
day, the newest download; the zip the workflow built was downloaded first: its
engine reports 0.8.3 and answers an assistant's handshake, 98 tools; the zip itself
was not started in game, generator 31 and its plugin source were, spikes 95 to 97).
Next, as the owner
left it: no new locale for now ("Usage is tight. Might be better saved for mcp retest
later on"), so goal A (the MCP test with him, below) is the likely next thing.

The work of 2026-12-04 and 05, by the owner's word on 2026-12-04 ("tag 0.8.2 and release it same
as the other ones, and then let's get to work on the lane fix. Then I think we go back
to biomes and locales work"):

1. Release 0.8.2: done. The work since 0.8.1 (generator 30), tagged `v0.8.2` and
   published on GitHub as a pre-release on 2026-12-04, the newest download. The zip
   the workflow built was downloaded first: its engine reports 0.8.2 and answers an
   assistant's handshake (98 tools); it was not started in game (generator 30 and
   its plugin were, spike 94). Before any later push, the check of the first push
   (this plan, "Before the first push of this work"): no game or binary assets, no
   secrets, no mail address, commits under the owner's no-reply address, no private
   place name (searched with line breaks allowed inside a name). The two pre-scrub
   bundles in `local/` are never pushed.
2. The lane fix: built, generator 31, released in 0.8.3 (`docs/spikes/95`). The remaining
   tests were run on 2026-12-04; the owner then made both calls the same day: the
   plugin's lane mirror is the left-hand route for every map ("Yes. We got it
   working. And this is cleaner than the old way"), and no highway speed at level
   junctions ("Agreed. I suspected some speed grading issues on certain generated
   maps separate from the left hand drive work. Especially in Cork"). Graaff-Reinet,
   Lock Haven and Cork were rebuilt at generator 31 and seen in game (spike 95, last
   section): traffic on the left on all three, the jammed junction clear.
3. Biomes and locales: Mediterranean Europe first, on Nafplio (owner, 2026-12-04, on
   the list of open rows: "Agreed with the first pick!"; the pick offered was
   Mediterranean Europe first, then Southern Africa on Graaff-Reinet). First version
   built and seen in game on Nafplio (BL-15, `docs/spikes/96`): the preset
   `med-europe-town` and the locale `mediterranean-europe`; the owner on its
   pictures: "Wow! Very good appearance. Instantly recognizable", then "It does kind
   of seem like a lot of grass and lawn though": the town ground there is dry now.
   Southern Africa, next in that order (`docs/spikes/97`): the preset did not read
   on Graaff-Reinet, whose map data has almost no houses; the owner, 2026-12-05:
   "Pick a new town". Makhanda was picked from a count of mapped buildings, added to
   the test places, built and seen in game: it reads there, so the locale
   `southern-africa` is on; the owner on its pictures: "Makhanda looks good."
4. The tracker's placements: finished (owner, 2026-12-05: "Finish the country
   placements in the tracker"). All 88 placements and the six rows of the gap check
   are agreed; no row or country is "proposed" any more. The four built rows they
   touched took their countries into their locale lines, unseen: the Falklands and St
   Helena (British Isles), Mongolia (post-Soviet), Andorra, San Marino, the Vatican,
   Gibraltar, Croatia, Montenegro and Albania (Mediterranean Europe), Lesotho,
   Eswatini, Malawi and Angola (southern Africa). 65 countries have a locale of their
   own.
5. No next locale for now (owner, 2026-12-05: "Don't worry about the next locale yet.
   Usage is tight. Might be better saved for mcp retest later on"): goal A, the MCP
   test with him, is the likely next thing.

Planned, not started: BL-9f, the 2 + 2 lanes test.

Finished before this: the biome and locale sessions A to D (2026-12-03, section
below), the bottom-cloud fix (generator 30, `docs/spikes/94`), the biome and locale
coverage tracker as data, and an audit of the plan and the docs against git, the code
and the spikes (2026-12-04). 0.8.1 was published as a pre-release on 2026-12-04.

What waits on the owner is under "Decisions waiting on the owner". The smoke copy
(`local/spikes/smoke/work-copy`) holds the generator 31 builds of Lock Haven, Cork,
Nafplio (the Mediterranean look, dry ground), Graaff-Reinet and Makhanda (active; both
with the Southern Africa look) and the plugin of spike 95 (the siren rule and the test
counts).

The two goals below were "the only two things in work" from 2026-11-28; neither is
finished, and the biome and locale work has gone first since 2026-12-01.

Order (owner, 2026-11-28): gang territories and the gang editor first, then the MCP
test, then the rest of goal B.

### A. MCP test with the owner

Goal: the owner polishes a map by asking an assistant, and the edits show in game.
Lock Haven is the test map.

1. Connect an assistant to the server: `python tools/dev.py engine mcp` (stdio), with
   `SAEARTH_LIBRARY` pointing at the library. Example requests: the table at the top of
   `docs/spikes/60-mcp-readiness.md`.
2. The owner's candidates: the university campus as one area edit, the Rec Center as
   the gym, building name signs, the big stores and the hospital.
3. Rebuild Lock Haven once, look in game.

Done when: each candidate was tried, what worked and what did not is listed in spike
60, and only the gaps the owner says matter are fixed.

State (2026-12-04): his first use, 2026-11-30, lost the server (`docs/spikes/79`); fixed
in 0.7.9 and replayed over stdio on a copy of his map; not used by him since. Spike 60
has no results from him yet. On 2026-12-04 his own assistant connection (the
`sandbox-earth` server in his Claude Code user settings, made from the app's Assistant
screen) was found pointing at a 0.7.8 application folder that no longer exists, so it
could not start; it now points at the unpacked 0.8.4 application folder (set again on
2026-12-05 after that release) and answers a handshake (98 tools, `list_maps`). Not yet
set to 0.8.5; set to 0.8.6 on 2026-12-06 (the unpacked folder in `dist/`). A new application folder is a new path, so the
connection has to be set again from the Assistant screen after each update. He will
test it from a fresh assistant session in a folder of its own ("to really stress test
it properly at some point").

### B. Missions generated for any map

Goal: the app generates a first chain of missions for whatever map the user made, and
the owner can play it from a new game. Lock Haven is only the test map; nothing is
written for one town.

1. The remaining objective kinds compile: defend, chase, take over a zone.
2. Contacts stand at their story places; an available mission shows a blip (built;
   to be seen in game together with the time-limit fix).
3. The opening: the player wakes at the starter house; help boxes for the first minutes.
4. A story generator: templates filled from the map's story places, contacts and zones
   give a chain of mission documents, deterministic per map; every generated mission
   stays editable and removable by hand, and regeneration keeps hand edits. Templates:
   timed delivery, collect and lose the heat, chase, defend, zone takeover, street
   race, drug dealing run.
5. Gang territories by rule (which gang holds which zone, as the stock territory
   system stores it), editable per zone.
6. In the app: generate, review, edit and switch on the story for a map; a gang editor
   that shows each zone's gang and lets the user change it.
7. One in-game proof run on the test map. Then the owner plays it.

Done when: a generated chain plays start to finish on the test map with no faults, the
same generator gives sensible chains on two other maps, and it is all reachable from
the app.

State (2026-12-04): 1 built (`docs/spikes/68`); a takeover and a defend played through
in game (spike 69). 2 built and seen in game, contacts at their markers with icons
(spike 73). 3 built, the first two opening boxes seen (spike 73). 4 built (spikes 68,
73). 5 and 6 built (56a08b0, 8ab66d8, the story panel). The owner has never tried the
gang editor and did not know it was built or how to use it (2026-12-04): it is the
folded section "Gangs and their districts" under a map's Build panel in the Library,
shut by default. Whether it needs to be easier to find is his call. 7 parked
("Parked", Gameplay).

## Staged for fixing after 0.11.0 (owner, 2026-12-27)

The owner's word: "this get a new pre release version and the issues get staged for
fixing later". The next session's primary work is the Rust rewrite (see below); these
wait behind it unless he says otherwise. Evidence and coordinates: `spikes/118`
(missions, rivers) and `spikes/119` (car parks).

Missions and story:

1. Race boat death: cause found in game (2026-12-27, `spikes/119`, "Seen in game").
   The course leg passes 0.3 m from a bridge pier in the river; the boat hits it at
   race speed, burns and explodes 4.5 to 6 s later, some way downstream. Fix: the
   course check keeps boat legs clear of bridge piers (and of any solid in the water).
   The harness cannot steer, so a player by hand may miss the pier.
2. Haircut errand left out: when the build's entrance rule replaces the barber the
   story chose, the mission is dropped (four of eight long stories on one test map
   compile 26 of 27). The story generator must use the build's rule.
3. Dirt race clock on a long course with few sharp bends: fails by about 17 s at a
   steady 11 m/s; a shorter course passes by only 2 s.
4. New-contact help box: never seen to appear; it queues behind the opening boxes.
5. A one-star wanted level picked up in the woods on the manhunt stays after the pass.
6. Text: one early mission names its item three ways; one outro asks for money right
   after the pay; one contact's last line still invites the player back; the boat help
   text says "the enter vehicle key" and does not name the key.
7. Never shown in game: any wreck fail, boarding a boat with a gamepad, the death
   respawn on a marker, anything heard.

World:

8. One dry row, 10 to 20 m, in a very narrow stretch of a stepped river reads as a
   ford. Two fixes were tried offline and rejected (`spikes/116`).
9. A thin concrete strip on the verge below a road on a rock cut.
10. A low cloud band shows as a flat milky wall on a hillside (cause inferred from the
    plugin's cloud lift; not looked into).
11. Campus paths through woods stay paved, by the rule; the owner may want them dirt.
12. The follow camera dips under the water on a rapid.

Car parks (seen in game on 0.11.0, 2026-12-27; results in `spikes/119`):

13. Seen in game: lots level and paved, parked cars still, bay lines drawn, steep lots
    empty, no frame-rate cost. Left from that look: an aisle on the bottom edge of a
    street's bank rolls a car about 20 degrees for 30 m; one lot is 6 % with a hollow
    against the 5 % cap; bay lines cross where two row patterns meet in a large lot;
    no traffic car was seen using an aisle; the gym instructor's prompt did not appear
    while the stock "Respect" box was on screen.
14. Road findings went up: aisles carry the lot's cross-fall, and an aisle meeting a
    street at a different height makes a kink of 30 to 45 %.
15. Some doors beside large non-store buildings still stand more than 0.5 m up.
16. Plazas, yards and forecourts are not graded; only mapped car parks are.
17. Only two of the eleven test maps were built with the new lots.

Defaults taken for the owner to rule on: lone woods paths drawn as dirt on every map;
terrain missions a fifth of a story, at most five; camps 30 m from mapped paths; no
boat course across a river step; the car park numbers in `spikes/119`; no base jump
(the elevation data has no cliffs; a helicopter drop would be a different mission).

## Open after the session of 2026-12-12 (nothing here is finished)

Note of 2026-12-15: the batch went out in 0.8.7 as generator 35 the same day (spike
104), without the car parks, which the owner has deferred. Every dev map has been built
and loaded in game since (spikes 107, 111), but the items below were not checked off
one by one, so they stand as written.

The day's record is `docs/spikes/101` (custom models, runs 1 to 8), `docs/spikes/102`
(the owner's play test, causes, rulings, state at the end of the day),
`docs/spikes/103` (cemeteries) and `docs/research/water-life.md`. On `main`, local and
not pushed when the day ended: everything listed as merged in spike 102. The owner
tests that build by hand first; what he finds goes into a new test note.

The batch from the play test (spike 102):

- Car parks (item 6): not merged. Step 1, parked cars only on level bays, is commit
  `20280b0` on branch `worktree-agent-a2948763a03c6813d`; it conflicts with the
  boat-depth change in `generate/parking.py`, `build/glue/mapextras.py` and
  `build/pipeline.py` and is merged by hand. Step 2, graded lots with flush aisles
  (`generate/carparks.py`), is uncommitted in that worktree without tests. Then the
  lot's collision, then bay markings on some lots. Measure per lot and per parked car
  before and after (the figures to beat are in spike 102).
- One generator version bump for the whole batch, then full builds of at least two
  test maps and a look in game at every item. Nothing in the batch was seen in game
  beyond a muted load run.
- Trees: the frame-rate benchmark before and after on the Lock Haven and rural test
  maps, and a ride through the reported spots (the rural map goes from about 35,000 to
  about 188,000 trunk boxes).
- Name boards: a business spelled two ways in two data sources gets two boards
  (`plan_signs` drops exact duplicates only; `_same_business` in `bizfronts.py` could
  be used). Boards on a stock model sit 3 cm off its wall, about 4 m up: look for
  z-fighting and whether they read.
- Shop doors: the candidate scan still uses street fronts only, so its scores can
  disagree with the build. Safe houses, forecourts, stock spray sets and garage bays
  still use the old door finder. One late change (room in front of a car-park door) has
  no test of its own.
- Signs above canopies: the raised panel for a low wall was never needed on the test
  map; it is tested on made-up data only.
- Boats and slipways: a slipway into a water body the build later drops keeps its
  lowered ramp (not handled). To see in game: a car driving down the ramp, the boat
  afloat.
- Cemeteries: no wall, fence or gate where none is mapped; no larger tombs; mapped
  single graves are not fetched. The pool guard now thins gravestones first on an
  over-full map: a change nobody asked for, to review. On sloping ground the plot
  model rarely fits, so a large cemetery is dense by its roads with lawn behind:
  judge in game whether a thinner, wider spread reads better.

Water (owner, 2026-12-12; staged plan in `docs/research/water-life.md`): boats with
people riding them on the water (the stock game runs boats on water-flagged path nodes;
our path writer can write them, no stage makes them yet); dams and weirs (two water
levels meet at a mapped weir today but no dam is drawn and the upper water ends in the
air); docks, quays, jetties, boat rental, bandstands and amphitheatres (not read);
a boat-race class of missions some day. First step proposed there: one hand-made boat
loop on one pool, to learn how the game's boats behave.

Custom models (decision 0017):

- The isolated test: a modder's agent with only a 3D program and the released tool's
  assistant connection, no engine source, on a different map; the owner has ideas for
  it. It needs a release that carries `set_building_model`, `export_ground_model`,
  `check_building_model` and `list_building_models` (0.8.6 has none of them). Until
  then every model edit in the tests went in by command line, not through the
  assistant connection.
- The test models were checked with two local scripts that import engine internals;
  `check_building_model` replaces them.
- The build log gives a model's floor in map heights, the check in game heights (less
  the datum): make them one.
- Against a build without edits, 8 ground triangles on each side differ outside the
  model outlines, up to 12 m out, besides the door stairs: not looked into.
- Not walked in game: the models' doors, door walks and stairs, and their collision.
- `export_ground_model` takes a box of at most 1 km: a model outside the box is made
  blind (one of the test models was, and the build named it).
- The owner does not want to go deeper into the test models themselves; they stay as
  they are, kept untracked under `local/`.

Housekeeping: the agent worktrees under `.claude/worktrees/` (five from this batch,
four merged) are removed once the car park work is taken out of its one; the day's
commits are pushed when the owner says.

## The owner's word of 2026-12-13 (before the Rust work)

- 0.8.7 was written by another model on his instruction, fast and straight to a
  release; this session's review is the polish pass (`docs/spikes/104`). His verdict
  after a few missions on Lock Haven: solid, the writing and design "drastically
  better", funnier and more like the base game, but in places it reads as machine
  writing. He will revise lines by hand (how: spike 104, "Editing the writing").
- Car parks (spike 102, item 6) are deferred until after the Rust rewrite. The work
  stays where it is: commit `20280b0` and the uncommitted step 2 in the worktree
  `agent-a2948763a03c6813d`, which must not be removed.
- The Rust rewrite's target: map generation at least 10 times faster ("MINIMUM"); the
  limit should be disk speed and cores. He intends to use the rust-anything tool
  (github.com/erkamyaman/rust-anything: record the original's behavior, port a slice,
  replay and compare).
- Wanted with it: a small edit must not need a whole world rebuild; minor edits in
  seconds, not the hour or more a large map takes today.
- After the Rust rewrite, on the list: a save upgrader or import tool, so a save
  survives an update of the tool or a rebuild of its map ("I don't want to lose saves
  after upgrades happen"; he expects the work to be complex and possibly unstable).
  Today the plugin keeps saves in a folder per map and per build
  (`saearth-saves/<map>/<build>/`), so a rebuilt map starts with no save. Nothing
  designed yet: what a save holds that a rebuild moves (mission numbers and progress
  flags, the player's place, owned houses, collectibles, zone holders, parked cars)
  has to be listed first.
- Other world-generation faults are minor and wait for fast iteration. One was fixed
  now: lamps on bridges (spike 104).
- Open, his to rule on (spike 104, "Changed without the owner's word"): the reward and
  wanted-level changes that came with story generator 5, the icons chosen for the new
  templates, and the lines taken from the base game.

## Rust work: the first measurements (2026-12-13)

Measured on Lock Haven from a frozen copy of d3793fd into a private library (the full
report, commands and raw files are untracked in `local/rust/`; one map only):

- A full build: 927 s on one core of 24 (CPU time equals wall time in every stage;
  no stage uses a second core), peak memory 3.6 GB. No stage is over 18 %:
  buildings 162 s, tiles 145 s, models 127 s, forest 112 s, streetscape 80 s, files
  62 s, banks 38 s, water 35 s, kit 33 s, road surface 24 s, script 24 s, the rest
  under 15 s each.
- Where the time is: 47 % in the Python interpreter, 39 % in NumPy (mostly very many
  calls on tiny arrays from Python loops), other native libraries under 0.5 %.
- Hot spots: the streetscape code 17 % (it runs twice, once as a probe inside
  buildings); the texture encoder `writers/_txd_dxt.py` 14 % (pure Python per pixel;
  97 % of the models stage, half of the script stage); the forest's occupancy test
  and ring distances 13 %; mesh conversion in tiles about 7 %; the audits in files
  7 %; `waterexit.trap_report` 4 %.
- Reuse today: one stored cut ("world", before shops; 1.6 GB). A rebuild with no
  change, or with only a story text changed, takes 44 s. Any change to a building,
  road, sign, shop or garage choice, any service scan and any engine code change
  means a full build; nothing is reused per tile or per stage below the cut.
- The same inputs gave the same output hash on the full and the fast path.
- Earlier build times kept in the dev library (not measured again): on larger and
  denser maps buildings plus streetscape are 44 to 53 % of a build and banks up to
  22 %.

What follows from it, to settle with the owner:

- Ten times is not reached by porting hot functions alone: with the encoder, the
  streetscape and the tile meshes made free, Lock Haven would still build in a little
  over half the time. It needs the tile and building work run on all cores (blocked
  today: the tile loop reads the whole world state, and Python threads share one
  lock) and work not done twice.
- Minor edits in seconds need reuse per stage and per tile, keyed by what each
  reads; the fast path's 44 s shows the floor of today's design.
- Ported code that must give the same bytes meets NumPy's summation order (about 375
  places), the platform's math functions (about 717), rounding rules (about 843),
  and two unstable sorts (`buildings.py:1472`, `water.py:946`). The owner's call:
  same bytes as the Python engine, or one generator bump per ported stage with the
  new engine as the reference.
- The rust-anything tool was read at v5.3.1, not installed: no telemetry or network
  code found; it records single functions with plain arguments as JSON, cannot make
  NumPy array arguments and does not compare files written to disk, so it does not
  fit the array stages and writers. Proposed instead: our own gate (the Python stage
  and the Rust stage on the same stored inputs, arrays and file hashes compared),
  Rust called in process through PyO3.
- First slice, started 2026-12-13: the texture encoder (bytes in, bytes out, exact,
  one texture at a time on all cores), with the gate.

## The speed work is 0.9.0 (owner, 2026-12-13)

"Target is 0.9.0, and my goal is to be able to rapidly iterate and fix maps." The
release this work leads to is 0.9.0; the measure of it is how fast a map can be
changed and seen again, not only the time of a full build.

The target for 0.9.0 (owner, 2026-12-13: "That's a good target"): full builds as fast
as work that keeps the output bytes allows, then a generator bump to go further
(decision 0018), and common edits rebuilt in seconds. The first aim of at least ten
times on a full build stands as the stretch; the edits are where ten times and more is
expected.

Done so far, on `main`, not pushed: the texture encoder in Rust (`engine/native`,
called in process), the same bytes as the Python one by a gate of synthetic textures
and by a full Lock Haven build with the output hash of the Python builds (927 s to
830 s; the models stage 127 s to 3 s); the package step ships the module and refuses
to ship without it. Not run yet: the changed CI and release workflows.

Second round, on `main` at 1e6e5c1, not pushed: speedups in Python that keep the
output hash (the streetscape's shared part built once and its lookups batched; grid
indexes for the forest, water exits, banks and the audits; tile meshes checked once and
kept as arrays). Measured from a frozen copy with nothing else running, full builds,
still one core:

| Map | Before | After | Output hash |
|---|---:|---:|---|
| Lock Haven | 927 s | 450 s | the same as before (`07b9ccb7...`) |
| Cochem | 993 s (already with the Rust encoder) | 572 s | the same as before (`533686e0...`) |

Largest stages now, Lock Haven: buildings 98 s, tiles 83 s, water 32 s, banks 30 s,
streetscape 27 s, road surface 25 s, kit 24 s. Cochem: banks 207 s (the beach trials,
each a full pass over the water lattice), buildings 91 s, tiles 58 s.

Read from the tile code, not built yet: the map has 576 tiles of 250 m; a tile writes
only files of its own name and appends to lists that can be merged in tile order;
moving the loop body (about 330 lines of closures over the world state) into a function
of the tile's own inputs would let the tiles run on all cores, estimated at 7 to 12 s
for Lock Haven's 82 s.

Third round, on `main`, not pushed (each change kept the output hash of both maps):
the tiles as a function of their own inputs, run in a process pool and folded in tile
order (`build/tilework.py`; 12 workers by default, `SAEARTH_BUILD_WORKERS`); the beach
planner checking each trial only where it can change, its core in Rust; the buildings
stage's second mesh pass redoing only the buildings whose doors move. Measured from a
frozen copy of dd22662, full builds:

| Map | At the start | After round two | After round three | Output hash |
|---|---:|---:|---:|---|
| Lock Haven | 927 s | 450 s | 353 s | the same |
| Cochem | 993 s | 572 s | 293 s | the same |

Largest stages now, Lock Haven: buildings 68 s, water 36 s, streetscape 29 s, road
surface 27 s, kit 26 s, files 19 s, tiles 16 s, script 14 s, zones 13 s, ring 13 s.
No stage is over a fifth of the build: from here the time comes off many stages a
little at a time, or by running the buildings on all cores as the tiles do (estimated
20 to 25 s).

Also on `main` (spike 105): install copies only the files that changed; `compare_builds`
and `tools/spikes/incremental_gate.py` show a plain build after an edit equals a full
build of the same inputs (seen on Lock Haven after a mission title edit); `check_build`
says in plain words what a rebuild redoes and whether saves carry over; stored work
keeps its paths relative (a copied library wrote into the one it came from); a rebuild
with no change takes about 35 s. Owed: one muted game run after a delta install of an
edit that changes placement files, to see that ModLoader serves nothing stale.

Not tried: a build stopped from the app with the pool running; the pool on Linux; the
full package step with the pool; the changed CI and release workflows.

Round four, on `main` at c549dc0 (not pushed): the mid-sized stages sped up with the
same output (water, kit, zones, ring, ground, findings, script; the game install hashed
once a build); two more stored cuts, after the road surface and after the streetscape
(spike 106: for 13 kinds of edit on Lock Haven and Cochem a plain build equalled a full
build of the same inputs, file by file; road, junction, rail and bank edits and a
removed building are still a full build); stored work keyed on the compiled module;
generator 36 (the bridge lamps of d3793fd changed output). Full builds from a frozen
copy of c549dc0, one other build running beside them:

| Map | At the start | Round three | Round four | Output hash at generator 36 |
|---|---:|---:|---:|---|
| Lock Haven | 927 s | 353 s | 293 s | `3e88131e...caa1b3` |
| Cochem | 993 s | 293 s | about 260 s (with its preflight) | `5b24a16d...9ad8bc5` |

These two hashes are the references for same-output work from here. Largest stages,
Lock Haven: buildings 69 s, streetscape 33 s, road surface 22 s, files 19 s, kit 18 s,
tiles 18 s. In work on the night of 2026-12-13: the buildings on all cores; a full
build of every dev map and of Cork; a muted in-game survey of each in a throwaway game
copy (`local/spikes/night/work-copy`), with the delta-install check owed above.

Round five, night of 2026-12-13, on `main` at 0bd4180 (not pushed), every step with the
same output hashes: the buildings' meshes and the streetscape's kerb chains and door
walks on worker processes; kit, props and findings without their all-against-all
searches (found on the dense maps: spike 107). Full builds from a frozen copy, other
builds beside them:

| Map | At the start | c549dc0 (spike 107) | 0bd4180 | Output hash |
|---|---:|---:|---:|---|
| Lock Haven | 927 s | 293 s | 225 s (at d919b16) | the same |
| Cochem | 993 s | 260 s | 228 s (at d919b16) | the same |
| York | | 614 s | 430 s | the same |
| Pittsburgh | over two hours (not recorded) | 1,502 s | 883 s | the same |
| Cork | 6,471 s | 2,271 s | 1,209 s | the same |

Largest stages now: Lock Haven buildings 43 s, road surface 23 s; Pittsburgh buildings
245 s, road surface 124 s, kit 70 s; Cork buildings 271 s, kit 171 s, findings 120 s,
streetscape 99 s, road surface 88 s. In game that night (spike 107): the bridge lamps
stand on the parapet; a delta install after an edit shows in game with no stale cache
(the check owed above is done). On a branch, waiting for the owner: a fix for river
beds drawn over inland water (spike 108, changes `terrain.col`, needs generator 37),
and the options for creeks on slopes.

Round six, same night, `main` at 593407f (not pushed), the same output hashes on all
five maps: road surface and buildings without their all-against-all searches and with
the surface pieces made once; the tile store (spike 109: a terrain tile kept by the
hash of its inputs, 10 to 12 s off an edit rebuild, about 1 GB a map). Full builds:
Lock Haven 189 s, Cochem 176 s, York 402 s, Pittsburgh 792 s, Cork 1,106 s. Largest
stages: Lock Haven buildings 35 s, tiles 16 s, files 15 s; Cork buildings 223 s, kit
183 s, findings 110 s, streetscape 99 s. An edit on Lock Haven: prop or kit about 100 s,
building height about 150 s. Spike 109 measured what runs after an edit although its
output does not change (zones, ground, forest, ring, the collision half of the files
stage: 35 to 50 s): that is step 3, typed stage boundaries. Under 30 s for an edit
needs props and kit made per region and buildings and streetscape per building, which
changes output: the owner's decision.

The owner's word of 2026-12-14 on what the night left open: (1) the river-bed fix is
merged and the generator is 37 (spike 108); (2) the creek options of spike 108: asked
to have them explained, not decided; (3) a map that lacks its country data: "Fetch it"
(the build downloads that one source instead of falling back; in work); (4) builds per
region or per building for edits in seconds: "Defer for now. We have achieved
substantial speed up even if it's less than 10x."

Reference hashes at generator 37 (full builds from a frozen copy of 15f40d7, the private
library): Lock Haven `c02026fd...4e86f7`, Cochem `ac8ff7ed...41189c`. Same-output work
from here is held to these.

Round seven (085e022, same output): eight all-against-all searches in kit, road signs,
parking, crossings and fuel forecourts now look only nearby; they were cheap on the
mid-sized maps and multiplied on the largest. Verified from frozen copies at generator
37: Lock Haven and Cochem give the reference hashes above, and the largest test map
gives `1871d0ac...20d974` both before (8df404a) and after the merge, which is its
generator 37 reference. Its full build went from 1,113 s (two other builds alongside for
the first third) to 785 s alone; the agent's own before figures were 1,048 and 1,118 s.
Left, measured and unchanged: the buildings stage (roof decisions), land cover and land
use in props, map data parsed more than once, and the walk layout in streetscape.

Generator 38 (b22859f; the owner on the pictures of spike 110: "merge and bump"): creeks
as ground beds and smooth-shored channels. Every test map was rebuilt in full from a
frozen copy, two builds side by side: 126 to 277 s for the nine smaller maps, 397 s and
839 s for the two dense ones, 967 s for the largest (785 s at generator 37 when run
alone; the share of the finer channel ground in that is not measured). One map stopped
at Buildings on an index error left by round six, which no gate map could reach; fixed
in 550536e with a test, and that map then built. In work on a branch, to merge only on
the owner's word: channels and beds in the far view, smooth beds and creek mouths, banks
that take the look of the ground beside them.

Generator 39 (d4e5cb1; the owner on the follow-up pictures: "bump to generator 39"): the
creek follow-ups of spike 110 (collision on coarser squares, stony dry beds, banks in the
ground's own look, streams on the radar). The largest map built alone at generator 38 in
807 s, so the finer channel ground costs it about 3 %. Every test map was rebuilt in
full at 39, two builds side by side, all clean: 114 to 250 s for the nine smaller maps,
379 s and 752 s for the two dense ones, 876 s for the largest. Not yet seen in game at
39: wading and driving on the new collision, the pause map. Left for a later round: the
join of a dry bed and a channel, creek mouths, a channel's zigzag in the far view, a dry
flat inside one channel, deep trenches on slopes (needs water rectangles the limit does
not leave).

Story text (704fed4): rewritten in a drier voice after the owner's review; the rules
are in `docs/story-writing.md`.

Later on 2026-12-14: the country fetch is on `main` (8df404a; a real build of a map
without its country downloaded it and gave the reference hash). Creeks, the owner:
"D and A" of spike 108: a stream under a set width is ground with a wet bed and no game
water, wider narrow channels are cut as a flat-bottomed band; in work on a branch
(spike 110), to be merged with a generator bump after his look at the pictures (merged
since: generators 38 and 39, above).

Evening of 2026-12-14, after the story text: an errand (eat, haircut, clothes, tattoo)
goes to the nearest shop of its kind however far it is from the first contact; it used
to be left out when none was within 2.5 km (ee95215). The command line prints its
results as UTF-8 whatever the console's encoding: a story command on a map with Greek
names had failed at the print on a piped Windows console, after its work was done
(8aa8908). Missions were switched on for every map of the dev library and for the
largest test map, and every one was rebuilt in full at generator 39 with the rewritten
story, from a frozen copy of ee95215, two builds side by side on the 24-core
development PC (so each a little slow), all clean. This is the table the documents
quote:

| Map | Full build, generator 39 | At the start of the speed work |
|---|---:|---:|
| Graaff-Reinet | 112 s | |
| Nafplio | 147 s | |
| Kiruna | 185 s | |
| Cochem | 186 s | 993 s (already with the Rust encoder) |
| Astoria | 189 s | |
| Lock Haven | 228 s | 927 s |
| Bellefonte | 242 s | |
| two more towns of the dev library | 168 s and 247 s | |
| York | 407 s | |
| Pittsburgh | 750 s | over two hours (not recorded) |
| Cork | 877 s (807 s alone at generator 38) | 6,471 s (an estimate) |

For users that is: a town builds in 2 to 4 minutes on that PC, a dense city in 10 to
15. Nothing was measured on another computer; one with fewer cores is slower and no
figure is promised for it. Dense cities stay experimental for what they build
(interchanges, thinned street furniture, the missing big-city look), no longer for
taking hours.

The owner in game, 2026-12-15, a generator 39 build of Bellefonte in his play copy, his
first play of generator 39 and of the rewritten story text: "bellefonte is great. this
is really coming together". He saw small world-generation faults with streets and
paths in tight alleys ("not unlike european cities", "not a big deal"); his reports
come later. He made it exact the same day: the alleys themselves look right on that
map; the faults are buildings that sometimes cross into the street, traffic that
struggles where there are many tight one-way alleys ("Im not sure if there is a
solution to this"), and sidewalk curbs that generate partly into the street where
streets connect, which "appears everywhere" and shows most in dense cities ("It's hard
to explain properly with words alone ... You need to see it"). He offered agent
sessions on that map to find junctions with the curb fault and watch traffic, and
otherwise his own reports when he has time. On the creeks: "the dry creek beds are OK - not sure a better way to deal
with this yet". He said nothing specific about wading or driving on the creek
collision or about the pause map, so the "not yet seen in game at 39" items above stay
not confirmed one by one (spike 110).

Where the speed work stands on 2026-12-15. Deferred by the owner: builds per region or
per building (step 4 below), car parks (until after the speed work), a save upgrader
or import tool. Agreed and not started: step 3 below, typed stage boundaries and the
early stop. Not verified: the changed CI and release workflows (nothing has been
pushed since 6c413be), the native module on Linux, a build stopped from the app while
worker processes run, the package step since the worker pools.

## Rebuilding only what an edit touches: the agreed plan (owner, 2026-12-13)

The design study is untracked in `local/rust/incremental-design.md` (read in code and
in one stored build; nothing built). The owner on its proposal and its recommendations:
"Agreed with the proposal. Go".

What it found: mission text, contacts, zone gangs, weather, the starter house, pins and
pickup moves already take the fast path (30 to 44 s). Other edits spread through shared
things: one collision file for the map, the atlas plan, model ids taken in record
order, service picks chosen as one selection, the height grid written in place by the
buildings stage. Road, rail, bank and junction edits change the grading and are
whole-map by nature; removing a building reaches the roads stage (outlines keep rivers
off buildings). A save already survives an edit that changes only models.

Steps, each with the gate "an incremental build equals a full build of the same
inputs, file by file, on two test maps":

1. Two more stored cuts (after road surface, after streetscape); the manifest hashes
   only changed files; install copies only changed files. Estimated for Lock Haven,
   with the tiles on all cores: a building, sign or look edit about 280 s, removing a
   prop about 150 s.
2. Each tile stored by the hash of its own inputs (needs the tile as a function of its
   inputs; the in-place writes to the height grid made explicit first). About 250 s
   and 125 s.
3. Typed stage boundaries, and a stage whose output did not change stops the rebuild
   there. About 180 s and 110 s.
4. Seconds: the buildings, streetscape and placement stages per building or region.
   That changes output: a generator bump (decision 0018).

Agreed with it: keep all stored work on disk during the 0.9.0 work and show its size
in the app before the release; stable model ids per tile after step 2; saves keep
today's rule, the app says when an edit will start a new save, the rest waits for the
save upgrader; before an incremental build the app shows what will be rebuilt and an
estimated time; a fixed atlas per preset is decided at step 3 after its draw-call cost
is measured.

## Next work session: speed, a major version and a Rust rewrite (owner, 2026-12-12)

The owner's word: "Iterating especially with larger maps is becoming tiresome. We need
to drastically speed up map generation. So, I'm proposing a major version bump and
rust-rewrite starting next work session." Not for the session of 2026-12-12; it starts
the next one. Nothing below is decided beyond that sentence.

What was known that day (superseded: at generator 39 these builds take about 4 and 15
minutes and an edit to a building, sign or prop no longer needs a full build; "The
speed work is 0.9.0" above): a full build of the Lock Haven test map took about 17 to
20 minutes, the Cork test map about two hours; every in-game check of a generation
change cost one such build per test map, and stored stages only helped when the world
stage was untouched.

To settle with the owner at the start of that session, before any code:

- What "rewrite" covers: the whole engine, or the generation stages and writers behind
  the same registry of engine functions (`saearth.api`), with the three front doors, the
  recipes, the override log and the app unchanged for the user.
- What the major version promises a user: same recipes and edits giving the same kind
  of map, or a clean break; whether builds of the old and new engine must match while
  both exist (rule 8, determinism, and how the golden recipes are checked).
- Where the time goes today: measure a full build per stage on a small and a large test
  map first, so the order of work follows the numbers (the plan has none yet).
- The target: how fast a large map must build to stop being tiresome.
- What stays as it is: MIT core with no GPL dependencies, no game assets, the ASI
  plugin, the Tauri app (already has a Rust shell), Python 3.12 where it remains.
- How the batch in work (spike 102) and later fixes land while two engines exist.

## Toward an alpha to show (owner, night of 2026-11-28)

The owner wants an alpha he can show. What he named for it: fast downloads (Overture),
missions and safe houses properly fleshed out (garages if possible), some real economy
(today a house can only be bought with cheats), and a way to find clothes shops and
barbers. His weekly usage resets 2026-11-29 09:00; that night only light work was done.

Done that night (all in the check; none of it seen in game or clicked through yet):

- A build with missions switched on and no missions makes a medium story first and
  says so in its result (`_story_for_build` in `api/build.py`). The app shows that note
  since 2026-11-29 (d7d1ad7).
- Mission rewards times 4 (`money_scale` in `data/story/templates.json`): a mission pays
  about 4,000 to 11,000, so a medium story pays for a first house. An interim fixed
  number, not yet following each map's house prices. Stories made earlier keep their
  old rewards until made again.
- Clothes shops and barbers: the finding is that they were never findable because they
  were never there. Their doors, scripts and icons are ready, but they are left out of
  every build because the unattended test could not work their menus (the player's
  controls stayed off; it may have been the test's key presses, not the game:
  docs/spikes/20). A build switch now turns them on per map ("Barbers and clothes
  shops (not proven yet)" in the app, `untried_shops` in the recipe), off by default.
  The owner tries one by hand, saving first; if he can buy and leave, they join the
  default list.
- The starter house can be chosen: `set_starter_house` (engine and MCP), and "Make
  this the starter" in the app's house table, with a way to hand the choice back.
- The Assistant (MCP) screen (its own section below).

Left for the alpha, in the order proposed to the owner (he decides):

1. Mission points never inside buildings (a broken first mission stops a story).
   Done 2026-11-29 (docs/spikes/69): checked offline, not seen in game.
2. Takeover missions: one zone box for the mission and the war; the crash that follows
   from the mismatch; red markers off dead enemies. Done 2026-11-29 (docs/spikes/69);
   the crash reproduced and the plugin guard proven in game; a takeover and a defend
   played through in game with their markers going as each enemy died.
3. Only rebuild what changed, and builds that survive an interruption: every other
   item is tested through builds. Done 2026-11-29 (docs/spikes/70): script-only
   rebuilds and builds that survive a dropped connection; per-tile rebuilds not.
4. Overture for roads and the rest, so a new map downloads in seconds. Done
   2026-11-29 (docs/spikes/71).
5. Economy proper: rewards that follow the map's house prices, income from held
   districts and owned property, the endless paid jobs.
   With it: the betting shop and the casino (section below).
   Done 2026-11-29 (docs/spikes/72): rewards scaled to each map's house prices (the
   fixed times 4 is gone); a cash pickup at every house bought and one at the starter
   house for held districts, as the stock game pays its assets and territory; a job
   board with 12 repeatable jobs drawn at random; the betting shop. Seen in game on a
   copy of Lock Haven: house income collected, the board starting jobs, a bet placed
   and won. Switches `income`, `work`, `betting` and a money panel in the app. The
   casino not started.
6. Safe houses: their own layer on the map, adding one's own, city rooms in a city,
   more real garages. Done 2026-11-29 (docs/spikes/74): built, tested offline and
   clicked through in the app; the game proof is in the spike.
7. Story structure: contacts with letter icons and chains, the save named after the
   last mission, the premise said in the opening. Built 2026-11-29 (docs/spikes/73):
   see the end of "Story structure" below.
8. Trees that are solid everywhere; the stock machines and food stands.

The alpha shipped as 0.7.7 (2026-11-30); item 8 is still open.

## Money without cheats: casinos and horse-race betting (owner, 2026-11-28; plan approved)

The owner: another easy way to get money is the casino and the horse races; plan to
add them. Both are stock behavior, so they fit the default (nothing invented), and they
belong with the economy work: missions pay a first house, gambling and side jobs are
the open-ended ways to earn.

What is known today, by reading, nothing tried:

- The service scan already picks a casino on a map where the data has one, and bars
  and clubs; none of them has a door yet. There is no betting shop among the services.
- The stock game runs its casino tables, slot machines, the wheel and the betting
  shop's horse races from scripts of their own, attached to the objects and rooms. Our
  script carries none of them. This is the same family as the drinks machines, arcade
  games and food stands (queue below): carry the stock scripts over at build time from
  the user's own files, never shipped.

To do, in this order:

1. Find out which of the user's stock scripts run the betting shop and each casino
   game, what they need (rooms, objects, models, text, saved values such as the
   gambling skill that sets the largest bet), and whether they can be carried over
   whole the way the side jobs were.
2. The betting shop first: one room, one script, the quickest way to money in the
   stock game. A new service kind, placed by rule where the map data has a betting
   shop or, where it has none, at a bar or a casino; its own radar icon.
3. Then the casino: a door at the picked casino into a stock casino room, with the
   games that carried over cleanly. Games that do not are left out and said so.
   The owner (2026-11-28): the betting shop first, and all of it controllable in the
   app: where the betting shop and the casino are, switching each on or off for a map,
   moving or removing them, the same way as the other services.
4. Keep the stock limits (the largest bet grows with the gambling skill), so it is a
   way to earn, not a money tap; any change to that is the owner's call.

Proven only when a person has placed a bet and walked out with the money in the game.
2026-11-29 (docs/spikes/72): steps 1, 2 and 4 done for the betting shop; seen in an
unattended run: the stock betting screen from our door and machine, a $5 bet won ($15).
The stock limits are the chips ($5 to $10,000) and the cash in hand; the betting block
reads no gambling skill (that limit is the casino's). The casino (step 3) not started.

Already on record for step 1 (docs/spikes/20-shop-doors.md, from reading the stock
script): the stock interior manager starts sets of scripts for the casino, the bar and
the betting shop by the name of the door used, as it does for the shops we already
have. But the casino game scripts (blackjack, slots, the wheel) call routines inside
the stock main script by fixed address, so they cannot run beside our script as they
are; the shop scripts do not have that tie. The betting shop is not on that list of
tied scripts, which is one more reason to do it first; check it. For the casino
games, the routines they call would have to be carried over with them, the way the
side jobs' code was (`scm/lift.py`): more work, and the reason the casino is second.

## Decided by the owner on 2026-11-29, after the night's three jobs

- Closing the app stops the app and everything it started, a running build included.
  The engine is not kept alive after the window closes. No change wanted.
- A build lost to putting the PC to sleep: he counts it as his own mistake; nice to
  fix, not a priority. (A dropped connection or a page reload no longer stops a build:
  a9dbee3, docs/spikes/70.)
- The stored world of the fast rebuild costs about 1.5 GB of disk per map, and a new
  version of the tool means one full build per map: both understood and accepted.
- Fast downloads: a few minutes of waiting is fine; ship with OpenStreetMap through
  Overpass as the fallback and for the details. Layercake looked at and left for later
  (docs/spikes/71).

Still open from that night, the tool's default until he says otherwise: the plugin's
guard against the stock gang-war crash stays in (it changes one call in the game's own
code, only when the road points an attack needs are missing); the pause map's legend
keeps the stock words for the reused mission icons.

Started next, 2026-11-29, three jobs: the economy with the betting shop; safe houses;
story structure.

## Release 0.7.0 and the owner's decisions of 2026-11-29 (afternoon)

- What a release is (owner): "Target audience is users who don't write code and don't
  compile applications. Windows gamers." A Windows application, an exe to double-click;
  he never asked for an installer and does not want one. Built by
  `python tools/dev.py package` (`BUILDING.md`, `docs/release.md`); a GitHub workflow
  builds the same zip and drafts a release for a version tag.
- He is happy with an alpha release once fuel stations and power lines are in (they
  are, 0.7.0), and will make the repository public himself, then push.
- Privacy, clarified: his developer name (GitHub name, the license line, commit author)
  is fine. What stays out is where he lives or has lived.
- Dense cities of the Pittsburgh class are experimental: beyond what the engine was
  designed for, with hundreds or thousands of small problems no script will get fully
  right. Look at this class again only after the generator runs on several cores, a
  full rewrite in Rust, or both. "DO NOT DO ANY TESTS ON PITTSBURGH" until then. No
  warning in the app about dense areas: the map preview shows the density.
  One kind named by him on 2026-12-03, from Cork's report 182: a crowded junction that
  comes out mangled (traffic lights where no traffic can pass, sidewalks wound around
  each other, zigzag guardrails). A known issue on dense, confusing maps, not a thing
  to fix place by place; he does not know whether the generator can fix them.
- New kinds of place (desert, jungle, Africa, Brazil, Japan): he will experiment
  himself. Not a directive to run jobs.
- Built garages: tinted concrete is good for now; an attached garage takes the
  building's color so it blends (it does).
- Driveways for other houses: deferred. "This gets too complicated for not a lot of
  gain." They only matter for pull-in garages or a later overhaul of neighborhood
  houses.
- The stock mansion room as a top tier of safe house: deferred; gameplay first; a user
  can customize a map.
- Power lines: committed on his word after the agent's own commit was blocked.

Open after 0.7.0, small: which fuel sign is the default (the station's name with
invented prices today; the stock sign is the other option); whether street wires skip
a span beside a single tree; a distant stand-in for the transmission towers; a look at
substations in game.

Known and left for now (owner, 2026-11-29): the stock help box "Respect - Lost. You
can now only run a six man gang!" shows at the start of every new game on a map with
gangs on. He always sees it and has not asked for a fix: "It's a side effect of how
we build the scripts most likely"; he has not tried recruiting yet. When it is taken
up: find what lowers the respect value at start-up (the gang territory being set by
the script is the first suspect) and set it the way the stock start does, so the box
does not show and does not cover the opening boxes.

Not proven for 0.7.0: first-run Setup clicked through in the packaged app by a person,
then build, install and play; the GitHub workflow (it cannot run before a push). The
workflow was proven on 2026-11-30 (`docs/release.md`).

## Patches from the owner's run of the packaged 0.7.0 (2026-11-29, evening)

He tried the standalone exe on a place never built before. Each patch went into the
source at once; version 0.7.1 was cut the same evening for his retest. He saw the
new power lines on that map and they look good.

- Barbers and clothes shops: "these items work fine" (owner, by hand in the game). They
  are ordinary shops now (`TESTED_SHOPS`), the switch is gone from the app, and the
  errand message that read "has no a barber" is fixed. Generator version 11.
- He pointed the fresh exe at his existing game copy and "couldn't immediately see how
  to resume found maps". Two changes: maps installed in the game copy but not kept in
  the library show at the top of the Library ("Found in your game copy") with Play,
  where they were a small note at the bottom with no way to play; and Setup has "Where
  your maps are kept" (`set_library_folder`, app only, not offered to assistants), so
  the app can be pointed at a library made before, or at a drive with more room. The
  folder is read at call time, so no restart. Clicked through in a browser against a
  test engine: the found list, the Setup item, choosing a folder, the maps appearing.
  Not done: bringing a found map into the library without its original folder (an
  installed map carries its name and files, not its recipe).
- "I lied. barber crashes" (owner, a new map of an Estonian island town, built by the
  packaged exe). Read from the runtime log and the loader's dump: access violation at
  0x00538103 in the game's own `CFileLoader::LoadObjectInstance`, reached from the
  streaming of a placement file while walking through the door, with a null new object
  for model 2681 (a stock interior prop that has an object.dat row, so a dummy). The
  same log's first lines say why: `pools at game init: dummy 4785/5000`. The map's own
  street objects had filled the pool the plugin raises to 5,000, and the interior's
  props (a whole file of interiors streams in at once) had no slots left. Not a fault
  of the barber: any interior on any map near its budget could do it (the Lock Haven
  test map starts at 3,249, which is why its barber worked). Fix: the plugin's pool
  is 8,000 and the map's own share stays 5,000 (`DUMMY_MAP_SHARE`), so 3,000 slots are
  always free; the stock game never has more than 2,500 dummies loaded. NOT proven in
  game yet: needs the new plugin in the game copy, the map built again, and the same
  walk into the barber. Barbers and clothes shops stay ordinary shops unless that
  retest fails.
- A Pro-Laps that could not be entered (owner, same map): it had the clothes icon on
  the radar and a door on its wall, and no yellow arrow. My first answer (a front that
  is not a pick) was wrong: he pointed out the icon, and only a shop with a door gets
  one. Checked against the built map: its one Pro-Laps entrance marker stood 0.5 m
  INSIDE a building footprint, where every other shop's marker stood 1 m outside its
  wall. Cause: when no spot in front of the chosen wall is clear, the door finder falls
  back to the door point without checking it (`DoorFinder.step_out`), and on an
  old-town outline that point can be inside a building. Fix: a shop door whose marker
  or exit point is not outside every footprint is not made, with a line in the build
  log; no door also means no icon. A test covers it. Not rebuilt or seen in game.
  Still open, the same fallback is used for the hospital and police restart points
  and should get the same check; and the wider question stays: a matched shop that is
  not a pick gets a front with a door drawn on it and no way in (8 clothes shops on
  that map). To decide later: make such fronts read as closed, or give more of them
  real entrances.

## Retest of 0.7.1 and version 0.7.2 (2026-11-29, evening)

- The barber crash is fixed, seen in game by the owner on 0.7.1 with the plugin updated
  and the map built again: "confirmed haircuts work". That proves the larger dummy pool
  (8,000, the map's share 5,000) on the map that crashed, and with it barbers as
  ordinary shops.
- A "super jank" Pay 'n' Spray on the owner's new map (report 165): "not even enclosed
  with a door, not clear what it is, and says pay n spray nowhere. it works but barely."
  It was the bay the tool builds where the stock spray garage does not fit: three
  plain concrete walls and a flat roof. He asked me to fix it myself, without an agent.
  - My first answer was wrong: a board in the tool's own font and no door. His word:
    "The point was the door, and the games pay n spray sign."
  - Done (`docs/spikes/77-garage-doors-and-spray-bays.md`): a bay gets the stock garage
    door like every other built garage, the game's own Pay 'n' Spray sign (look
    `sign_pay_n_spray`, read from the user's install at build time) on a board over the
    door, and its own colors.
  - Found on the way, from an in-game picture of spike 74: the door of every built
    garage stood edge-on in the driveway, half sunk. The door spot was right; the model
    was not turned or lifted for its own axes and origin. Fixed for all garages.
  - Tested by code and against the real game files (the sign is read and written, the
    door is upright across the opening). NOT seen in game: the owner was playing, so I
    could not launch it. If a door does not open, the build switch `garage_doors`
    turns them off (CLI and MCP `switches`; the app's panel does not show it).
  - Not done, for later: the stock spray door model with a front wall round it (it is
    narrower than the bay); the stock garage building beside a business too big to
    replace, instead of a bay (I started it and took it out again: it puts a 10 x 16 m
    shed on ground that is only checked against buildings and car roads).

- 0.7.3, found by reading the owner's rebuilt 0.7.2 map back (not in game): a spray
  pick with a deep forecourt and free ground beside its business got two bays, one in
  front and one on the side. One pick, one garage now (the side bay). Also seen, not
  fixed: a mapped garage beside a safe house pick that makes no house is still turned
  into a shell, with a door that never opens (three on his map).

- 0.7.4, after the owner's first look at a built garage in game (reports 166 to 170):
  the door works but the garage was "extremely jank looking" (rusty industrial door,
  too wide, a gap over it, a sloping grass floor), and the door did not close on a
  car parked at the back of his 12 m garage (the game's box covered the front 6.5 m).
  Reworked: a front wall round a fitting stock door (safe house door on houses, the
  spray door on bays), a level floor with an apron, a closed roof, the box as the
  whole inside. Checked by tests and an offline drawing, NOT in game.
- Open: the game froze on the owner's 33rd fast F7 jump (no fault address). Not
  reproduced, cause not known.
  2026-12-01 (docs/spikes/80): a freeze of the same kind (a hang, no fault address)
  was reproduced on Astoria and fixed: a stock canopy model defined twice, so the game
  retried loading it forever. Generator 18 defines each model once and refuses a map
  that defines one twice. Whether the F7 freeze had this cause is not known; that map's
  current build has no model defined twice.

- 0.7.5: the owner's 0.7.4 build crashed the game on launch. My mistake: the new
  door models were placed by their stock ids, which a map does not define. Fixed (the
  map defines its door models itself, early enough for the game to move them), and
  the build now stops when a map would place an undefined model. Checked on his real
  build files, NOT in game.
- To look at in game: whether the door of the stock Pay 'n' Spray building the tool
  places still opens (its model is defined after the game reads object.dat;
  docs/spikes/77). Done 2026-11-30 (spike 79): it closes and opens on a car driven in.

- 0.7.6: the 0.7.5 build crashed on launch as well (my line emptied the doors'
  collision list). The owner: "you can't just declare things fixed and NOT smoke test
  it". Rule from now on: a change to what the game loads is launched in game by me
  (muted, in the test copy `local/spikes/smoke/work-copy`) before it is called fixed.
  First runs: the game starts on his map with the collision in place; the garage and
  a spray bay look as designed. Not yet shown in game: doors opening and closing on a
  car, a respray (the runner put the car on the roof).
- To do: a way for the test runner to set a car on a given floor, not the highest
  ground (garage and respray tests).

- 0.7.6 in game (2026-11-30): a map built from scratch by 0.7.6 launched by me in
  the test copy (starts, garages and bay as designed); the owner, briefly by hand on
  his own map: "the garage works, and looks good". He calls it the alpha release
  candidate. Still to try in game: a respray in a bay, the door closing on a car
  parked deep in a garage.
- 0.7.9, 2026-11-30 (spike 79): the owner's rebuilt Lock Haven had
  a Pay 'n' Spray (Flemington) 0.96 m above the ground at its door. The ground under a
  stock set and 3 m in front of its door is now levelled by whole terrain cells, its
  forecourt starts at its floor, a set on ground rising over 3 m becomes a bay, and a
  step left over is a finding (generator 17). Driven into and resprayed in game by me
  on a copy of his map. His attempt to fix it through an assistant lost the MCP
  server: engine errors reached the assistant as "Error executing tool" only, and the
  unfiltered marker list (17.6 MB) went over the client's 16 MB. Fixed in the front
  door (error text, a 4 MB answer guard) and with a marker box.
- Before the first push of this work (2026-11-30) the tracked files and the unpushed
  commits were checked for what must not be published: no game or binary assets, no
  secrets, no mail address, commits under the owner's GitHub no-reply address. One
  find: the real name of the private rural test map had survived the earlier scrub in
  six places where it was split over a line break. Replaced by "Rural Test", and the
  unpushed history rewritten so no old version of those files holds it. Commit ids
  cited in older write-ups are from before that rewrite and no longer exist.
  A scrub must search with line breaks allowed inside a name.

- Mod garages, for an update soon (owner, 2026-11-30: "this also means we can
  implement mod garages in an update soon"). The service is already picked
  (`mod_garage` in `data/services/stock-services.txt`) and never built. What 0.7.6
  gives it: a built bay with a front wall round a stock door, the door model defined
  by the map, the garage box as the whole inside, a stock sign on the roof
  (docs/spikes/77). What is still to find out, in this order: which stock script runs
  the mod shop and whether it can be carried over the way the side jobs were; the
  stock mod shop doors and signs and which garage types they go with; which cars each
  kind of shop takes. Launched in game by me before it is called working.

- Done in 0.7.7: the basemap under the app's 2D map view. The owner keeps
  OpenStreetMap's own tiles (2026-11-30, decision 0008 addendum, replacing its
  2026-11-24 line); the app now follows their tile usage policy: it names itself in
  its User-Agent (`SAndboxEarth/<version>`) and the credit is always on the map.
  Not the scenic ring: a map pinned to Overture, every map made since 2026-11-29,
  takes the ring's land cover from ESA WorldCover.

## Economy and difficulty: the owner's word after the first results (2026-11-29)

- The aim, in his words: "I'm just trying to make it so the economy works and is fun.
  It doesn't have to make a lot of sense, it just needs to be balanced enough to be
  fun." Tune rates for play, not for realism.
- Icons: the dice (the stock casino icon) for the betting shop, and for the larger
  casino once that exists.
- The casino is not for every map by rule. Leave it to the user: a choice per map to
  have a full casino or only the smaller betting shops, and the user can place one by
  hand on the map. The betting shop stays the default way to gamble.
- Difficulty, to tune later, not now (he has not played the reworked missions yet and
  does not want to overcomplicate): the missions he played were very easy. The defend
  waves ended soon, and he finished races with minutes to spare even in slow cars. He
  may not have got far along a chain. Easy at the start is fine while things are
  being tuned. When it is taken up: start from the six difficulty rows the story work
  added (docs/spikes/73) and from his play of the new chains; time limits for races
  and the number and strength of defend waves first.
- Open from the economy and story reports, for when he has played with the money: the
  income rates (every house owned pays about 26,000 an hour on the test map, which may
  be generous); whether the starter house pays; the dollar icon for the job board,
  shared with dealing missions; errands paying a full mission's reward; when the next
  contact opens; the stock words in the pause map's legend.
- [x] (built and seen in game 2026-12-02, night, `docs/spikes/88`: a mission's reward may
  carry respect; a new game sets the mission respect total to 360, so one point is one
  point of total respect; the story generator gives 12 to the first gang mission in
  chain order. In game on Lock Haven: total respect 0.0025 at a new game, 12.003 after
  passing a mission that carries 12. A story made before gives none until it is made
  again. Recruiting: confirmed working by the owner on 0.7.10, 2026-12-03 (a three-man
  gang). The other respect rewards and the
  "Respect - Lost" box stay with the tuning below.)
  Respect and recruiting (general, not one map; owner, 2026-12-02; the premise below
  did not hold: on 0.7.10, before any respect reward existed, the owner recruited a
  three-man gang with respect earned in normal gameplay (owner, 2026-12-04); only the
  generated missions gave none). Recruiting never opens. The game lets the player recruit only from 10 total respect (two followers
  below 60, then more, seven at most; gta-reversed `CStats::FindMaxNumberOfGroupMembers`),
  and nothing in our generated script gives respect: no mission, side job or start-up
  step writes a respect stat. The recruit switch itself is on (the game starts with it on
  and our script never calls `SET_PLAYER_GROUP_RECRUITMENT`, 07B4). Owner: "Below 10
  respect is none. That's why. They should give 10 respect when you clear the first gang
  mission or something. None of the economics or gameplay is tuned yet." So: clearing
  the story's first gang mission (or the like) brings respect to at least 10, which
  opens recruiting there; the other respect rewards go with the tuning in this section.
  When it is taken up: read which stats the game adds into total respect (stat 64)
  before choosing what to raise; check the respect at a new game in game, together with
  the "Respect - Lost ... six man gang" box (known item of 2026-11-29 above), whose
  number does not fit a start under 10 respect and is not explained; and have the early
  missions say how to recruit (decided in `docs/research/gameplay-loop-plan.md`, not
  built).

## Biomes and locales (plan approved by the owner, 2026-12-01)

The largest piece of world generation not done yet, and the aim is complete coverage
of the world over time. The plan, the owner's decisions and the two coverage trackers
(every climate class, every country) are in `docs/research/biomes-and-locales.md`.
The trackers are data since 2026-12-04 (`data/locales/coverage.txt`): when work lands,
change its row there and run `python tools/dev.py py tools/coverage_tables.py`; a test
fails when the document, the data and the tables a build reads disagree. How far the
work is is said there only, not restated in this plan or in STATUS.

- Decided: the country picks buildings and signs, the climate picks the nature; summer
  only for now, snow later after studying the existing winter mods; a research test
  for left-hand traffic; the European town first, then Nordic and post-Soviet, then
  East African; Asia (East, Southeast, South) and Latin America added.
- Large countries are split by state or province (owner's question): a state's style
  wins over its country's; the US is split by state (the tracker's rows), Canada is
  one row.
- Reference: how the base game's map artists styled each region by hand (Los Santos,
  San Fierro, Las Venturas, the counties); the plan has a section on it, and a survey
  of each stock region's palette comes before the first preset.
- Order: country lookup and locale plumbing; the locale presets in that order, with
  the left-hand traffic test and the new biomes beside them; fonts for the missing
  scripts; narrow streets; snow.
- Test towns: one per row, chosen for variety and agreed by the owner (2026-12-01),
  in `docs/test-places.md`, the one list of test places. Add a town there before
  testing a new kind of place.

Tasks (defined in `docs/research/biomes-and-locales.md`, "Task list"); state:

- [ ] BL-1 country and region lookup (owner, 2026-12-02: from Overture's division
      areas, option a). Built 2026-12-02: the map-data source "Country and region"
      (`fetch/country.py`, the same request as the Overture store's division areas),
      the build log line `country: ...` and the manifest's `country`. Read from real
      data: Lock Haven US, US-PA; Astoria US, US-OR (on the border river); Cochem DE,
      DE-RP (43 to 81 MB read, 6 to 27 MB stored). Lock Haven checked 2026-12-02: a full
      build from today's code (BL-9e, BL-1, BL-2 in it) is byte for byte the 0.7.10
      build (3,218 files), and its log and manifest name US, US-PA, locale us. Seen
      since in full builds: Murmansk, Kiruna, Astoria, San Luis Obispo, Nafplio,
      Graaff-Reinet; Jinka not built since.
- [ ] BL-2 locale table and preset choice: built 2026-12-02. `locale` lines in
      `data/locales/locales.txt` (by country, or by region where a large country is
      split; a preset per biome); the building preset is the recipe's, else the
      locale's for the biome, else the default; the biome's own only without a locale.
      The table holds the two US presets (us and default alike), so every map keeps its
      preset; the build log names the locale and the manifest records it. Lock Haven
      byte for byte unchanged (checked with BL-1); Socorro not rebuilt (its arid
      choice is covered by the tests).
- [x] BL-3 biome and locale in the app (job A, 2026-12-03, `docs/spikes/92`): the recipe
      setting `locale` wins over the country's; the app's "Settings for the next build"
      shows Biome and Locale, each with the automatic value and why, and the next
      build's building style. Proven on Lock Haven: locale set to central-europe in the
      app, the build used it (log: "the map setting; automatic would be us"); set back
      to automatic, the build was byte for byte the generator-25 build. The app's
      automatic biome reads the climate class only.
- [x] BL-4 left-hand notice: built 2026-12-02. The build check shows "Driving side" (a
      warning, not required) when the country drives on the left
      (`data/locales/locales.txt`, `traffic left`) and the map's setting is right; the
      default stays right. Seen in the app on Cork (2026-12-03, job A, spike 92): "Traffic
      in this country (IE) drives on the left; this map's traffic will drive on the
      right."
- [x] BL-5 stock region palette survey: `docs/research/stock-region-palettes.md`
      (2026-12-01; read from the catalog, no texture viewed yet: each candidate look
      needs a contact sheet before a preset uses it)
- [x] BL-6 US West Coast and Pacific Northwest preset from San Fierro's palette (owner,
      2026-12-01: the Pacific Northwest must not look like the north-east; Astoria)
      First version 2026-12-03 (job D, `docs/spikes/91`, generator 27): region line
      `us-west` (US-CA, US-OR, US-WA) with `us-west-coast-town` (San Fierro's painted
      Victorian siding, cedar shakes, brick and stucco downtown, conifer-led woods),
      `us-california-town` in the mediterranean biome, the desert town in the arid
      biome. Seen in game (`local/shots/bl6-astoria/`, `bl11-slo/`): Astoria's pastel
      siding houses on the hills, brick downtown, conifers; San Luis Obispo's stucco
      and brick downtown. Open: about half of San Luis Obispo's houses have flat
      roofs (the general 80 %-fill rule for a pitched roof meets L-shaped ranch
      houses); its mission is a white flat block with a spired tower; Astoria's
      weather (CO-9).
- [x] BL-7 European town preset (Cochem). First version 2026-12-02 from existing looks
      (`data/presets/eu-central-town.txt`, locale `central-europe`): plastered houses in
      pale colours, steep slate and clay-tile roofs, no porches, stone churches, the
      neutral (European) road signs, German, French and Dutch building names. Seen on
      Cochem in game (camera shots, `docs/spikes/84`): the first build's roofs were two
      thirds flat (attached rows never got a pitched roof); with the new class key
      `attached=yes` the old town reads as steep slate and red tile. Owner (2026-12-02,
      from the camera shots with the white markings): "very good", clear progress since
      the map was last played. Not done: half-timber (no stock texture), the kit,
      vineyards; driven in game by the owner not yet.
- [x] BL-8 Nordic and post-Soviet presets (Kiruna, Murmansk). First version 2026-12-03
      (job B, `docs/spikes/89`, generator 26): locales `nordic` and `post-soviet`, presets
      `nordic-town` and `post-soviet-town`, white markings. Seen in game (camera shots,
      `local/shots/bl8-kiruna/`, `bl8-murmansk/`): Kiruna's Falu red, ochre and white
      wooden houses; Murmansk's panel blocks of five to nine floors, wooden houses at the
      edge, Cyrillic boards. Open: zone names on maps downloaded before 5a6edb7 stay
      unnamed until their place names are made again (owner's call; the fix itself is
      in, generator 29); Norway's and Finland's yellow center lines and the codes left
      on the default locale (owner's calls); the kit is still the north-eastern US one
      and the road signs the neutral default (spike 89);
      no log walls, standing-seam roofs, balconies or onion domes in the stock set.
- [x] BL-9 left-hand traffic research test (Cork): `docs/spikes/82-left-hand-traffic.md`
      (2026-12-02; in game on Lock Haven and Cork). The path files alone can do it:
      plain pass-through nodes joined, then each two-way road two one-way chains on the
      left with an entry and exit per road at junctions (the spike-only switch
      `left_hand_traffic`). Cork fits only after heavy thinning (busiest file 1,010 of
      1,024; compiled from the right-hand build's world; an end-to-end left-hand Cork
      build followed the same day under BL-9e); a denser left-hand centre would need
      harder thinning or be refused (inferred; Graaff-Reinet was refused, 2026-12-03).
- [ ] BL-9a street furniture, signals and parked cars on the left: wired to the setting
      with BL-9e (signals keep the heading that faces the arriving cars, so on the left
      kerb they take the short-arm model); signals and sign posts seen in game on Cork
      (BL-9e, PR-1), kerbside parking on the left not yet looked at. Left-hand road markings
      (2026-12-02): the lane lines are mirrored across the road on a left-hand map
      (forward lanes left of the centre line, the median edge of a one-way carriageway
      on its right; `roadlook.look_lines`). Seen on Cork (2026-12-02): every line
      white, but the mirror makes no visible difference there, since in the white
      style all lines look alike; it would show with the `us` style on a left-hand map,
      none built yet (`docs/spikes/85`).
- [x] BL-9d left-hand junctions where split roads meet one-way roads: traffic crosses
      the junction's own node (cars off the road near Cork's junction c2, and few cars
      reached it; spike 82). Closed 2026-12-04: no road is split any more (BL-9b).
- [x] BL-9b the plugin route for left-hand traffic (owner, 2026-12-02: worth researching,
      later; the left-hand route for every map since generator 31, 2026-12-04, last
      entry below). The plugin would flip the side of each path line the game puts its lanes
      on, so the path files stay ordinary two-way roads: no doubled navi nodes, no
      thinning, no split junctions; the lights need nothing (a car stops by its link's
      phase, a pole shows its phase by its heading; read in gta-reversed). The functions
      that place cars in lanes (`CCarCtrl::GenerateOneRandomCar`, `PickNextNodeRandomly`,
      `UpdateCarOnRails`, `SteerAICarWithPhysicsFollowPath`, `JoinCarWithRoadSystem`) are
      still unreversed there, and the lane formula (`CCarPathLink::OneWayLaneOffset`) is
      inline, so its uses are found in the machine code. Steps: set up Ghidra on a copy of
      the 1.0 US exe (never the install's own); count the places that put a car in a lane;
      flip the main one on Lock Haven and see whether traffic moves over; then decide: if
      the places are few, the plugin replaces the path-file route behind the same setting;
      if they are scattered, the path files stay.
      Census taken 2026-12-03 (`docs/research/left-hand-traffic.md`, reading only): the
      places are few and alike (26 reads of one lane-width constant in 8 functions, plus
      a bicycle nudge, a turn-by-lane preference and the siren pull-over to check). No
      prior art. Prototype waits on the owner's word.
      Prototype built 2026-12-03 on the owner's word ("Yes. Build the prototype"; commit
      629eb0d, `docs/spikes/93`): the recipe setting `lane_mirror` (with `driving_side`
      left; not an app switch) keeps the paths two-way and has the plugin mirror the
      lanes. Seen in game in the smoke copy: Lock Haven 365 of 366 mid-street sightings
      on the left (mirror off, same files: 0 of 426), busiest path file 381 navi nodes
      (split: 974); Graaff-Reinet, refused by the split route, builds (busiest file 612)
      and drives on the left (291 of 292). Cork, same day: builds with its busiest
      file at 673 (split: 1,355 before thinning), 380 of 381 mid-street sightings on
      the left (mirror off: 0 of 362), 78 of 78 on roads mapped 2 + 2 (driven as
      1 + 1); on one-way two-lane roads the two lanes swap sides. Open, seen but not
      explained: a jam at one Graaff-Reinet junction where a two-way road joins a
      divided road, on both first visits with the mirror on and never with it off
      (each time the first look point of a new game, so next: the same junction later
      in the list); lane 0 off its side more often with the mirror on (19% against
      7%). Turns by lane could not be measured from 2 s logs (needs a direct count).
      Not tested: sirens, racing. Owner's call: make it the left-hand route for every
      map (then the split route and its refusal go).
      Owner, 2026-12-04, after asking whether the plugin had fixed the too-dense
      refusal: "Sounds like we need to do more testing still." It has, on the maps
      that use it, but `lane_mirror` is off by default and only a recipe file can set
      it (no app switch, no engine function), so an app user who picks the left still
      gets the split route and its refusal (`KNOWN_ISSUES.md`). Tests still to run
      before the decision: the Graaff-Reinet t1 junction later in the shot list (was
      the jam the first traffic of a new game?); a direct count of turns by lane (a
      plugin counter in `PickNextNodeRandomly`, or 0.5 s logs); why lane 0 strays
      more with the mirror on; a car pulling over for a siren; a street race. Then:
      "left" takes the mirror by default (an app and engine switch), Cork and
      Graaff-Reinet rebuilt and seen in game, the docs and the known issue updated.
      Tests run 2026-12-04 on the owner's word ("let's get to work on the lane fix";
      `docs/spikes/95`, Graaff-Reinet, in game): the t1 jam comes back when t1 is
      not the first look point, and goes when the highway bit is taken off the path
      nodes round it (cars standing within 25 m: 373 of 510 sightings, then 59 of
      340; fastest car 130 km/h, then 60), so it is trunk-road traffic at 2.3 times
      the cruise speed meeting a level junction, which the left-hand tight turn makes
      worse; a rule for every map, not built. Turns by lane counted in the plugin:
      mirrored (the left-hand lane turns left about three times in four either way).
      Lane 0's strays: cars about to turn left from the left-hand lane, logged with
      the lane of their next road. Sirens: the stock rule swerves cars to the right;
      the plugin now mirrors it with the rest (99 swerves, all steering left; mirror
      off 101, all right). A computer-driven car with no other traffic: the plain
      kind keeps left in 124 of 125 logs and arrives, the racing kind arrives as fast
      as with the mirror off. Not tested: a race of several cars, road blocks, a
      person driving, Cork and Lock Haven with the new plugin. Still the owner's
      call: the mirror as the route for every left-hand map.
      His call, 2026-12-04: "Yes. We got it working. And this is cleaner than the old
      way." Built (172f87e, generator 31): `driving_side` left alone writes `[traffic]
      mirror_lanes=1`; the path-file route (`left_hand_traffic`), its too-dense
      refusal and the recipe key `lane_mirror` are gone; the app's note under the
      switch, the known issues and the changelog say so. Rebuilt and seen in game:
      Graaff-Reinet (207 of 211 mid-street sightings on the left, t1 clear), Lock
      Haven (385 of 385, 368 of 369) and Cork (316 of 322; busiest path file 673).
      Not tested, as above: a race of several cars, road blocks, a person driving.
- [ ] BL-9f two-way roads with more than one lane each way (owner, 2026-12-03: "Add the
      2+2 lanes test to the plan"). Today the path compiler writes every two-way road
      as 1 + 1 and every one-way road with at most 2 lanes
      (`CompileOptions.max_lanes_two_way`, `max_lanes_per_direction`), because no stock
      two-way link has more than one lane each way: the stock game's multi-lane roads
      are pairs of one-way carriageways (`docs/research/path-nodes-format.md`, open
      test 4, never run). Mapped two-way roads with more lanes drive as 1 + 1: Cork 347
      roads, 10.4 km (136 of them 2 + 2, 4.6 km), Lock Haven 12 roads, 0.6 km (8 of them
      2 + 2). The game puts lanes 5.4 m apart (lane centres 2.7 and 8.1 m either side
      of the line on a 2 + 2 link), so a 2 + 2 link needs about 19 m of drawn road
      (`game_min_width_m`, docs/spikes/10) or the outer lanes run onto the kerb.
      Test: compile 2 + 2 and 2 + 1 links with the cap raised, first on a right-hand
      map (Lock Haven), and see in game lane use, cars off the road, junctions and turns
      by lane; then on a left-hand map with the lane mirror (BL-9b). Then decide:
      raise the cap (with or without widening), or turn such roads into pairs of
      one-way carriageways as stock does. It changes every map's traffic paths, so it
      needs a generator step and the owner's word before it is on by default.
- [x] BL-9e driving side as one map-wide setting (owner's decision 16, 2026-11-27; built
      2026-12-02): recipe setting `driving_side` ("right" or "left", default right), in
      the app's build settings, `set_build_switches` and `engine switches
      --driving-side`. It drives the carriageway split, the path files (the BL-9 route),
      the road-sign posts, street furniture, kerbside parking and bridge lamps; a map too
      dense for left-hand paths is refused with a plain message at the paths stage.
      Seen in game 2026-12-02 on a full left-hand Cork build through the setting
      (`local/shots/cork-lh-e2e/`): mid-street cars 351 of 357 on the left, none on the
      right; near junctions 112 of 122; 0.6 % of sightings off the road; the busiest
      path file 1,010 of 1,024. Sign posts: 554 of 596 on the left of the arriving
      traffic, a stop sign seen on the left kerb. Lights on the left kerb not seen: Cork
      had none (below, PR-1).
- [x] PR-1 (found and fixed 2026-12-02 on Cork, seen in game) traffic lights
      were dropped on dense maps: the prop budget (7,000) kept mapped features first,
      and Cork's 59,392 mapped trees and 5,923 lamps filled it, so all 593 lights went
      and every signalled junction was unlit in the path files. The budget now keeps
      signals and stop signs first (`props.BUDGET_FIRST`); maps under the budget (Lock
      Haven, Cochem, Kiruna) are unchanged. GENERATOR_VERSION 22. Rebuilt Cork keeps
      all 593 lights (unlit approaches 732 -> 139, where none could be placed); in game
      a light on the left kerb faces the arriving cars and shows red
      (`local/shots/cork-lh-lights/light_close.png`).
- [x] PR-2 (found 2026-12-02: why Cork builds slower than Pittsburgh) the parked-vehicle
      lots step tested every mapped parking space against every car park one point at a
      time: on Cork (1,281 car parks, 32,070 mapped spaces) 42.8 million tests, about
      50 of the build's 148 minutes (`local/spikes/cork/prof_parking.txt`). Fixed
      (centres once, each lot tests only the spaces in its box). Confirmed on a full
      Cork rebuild: output byte for byte the same as before the fix, and the zones
      stage 2,128 s -> 259 s (the build about 31 minutes shorter). Smaller Cork extras
      not looked into: elevation 8 min, findings 7 min.
- [x] PR-3 (found 2026-12-02 framing the owner's Cork shots) landmarks mapped with
      building parts: St Fin Barre's Cathedral came out as a few small houses and a
      hole (its parts covered 60 % of it and replaced it, each typed on its own). Fixed
      in the code (`docs/spikes/86`: parts replace an outline only at nine tenths
      cover, else the outline is drawn whole; parts take the outline's class; no
      steeple or stand-in on a part). GENERATOR_VERSION 24. Seen in game on Cork: the
      cathedral is one stone church with a steeple; it still reads like a block with a
      spire (plain rows of windows, one spire of three), noted, not changed.
- Owner's call (BL-9c): joining plain pass-through nodes for every map (right-hand Cork's
  busiest path file 668 to 488 navi nodes); changes every map's paths, so it needs a
  right-hand test in game and a generator step.
- [x] BL-10 East African preset with its own small-building floors (Jinka): built
      2026-12-05 (`east-africa-town`, locale `east-africa`; `docs/spikes/98`)
- [x] BL-11 new biomes, one at a time. Boreal first (2026-12-02, `docs/spikes/83`):
      table and looks built on Kiruna; the first in-game look found three blend
      textures tiling as stripes, swapped for whole-tile ones; seen again in game
      (camera shots): grass, gravel, bog, peat and pine woods read right up close.
      Boreal seen on Murmansk too (2026-12-03, spike 89). Mediterranean second
      (2026-12-03, job D, `docs/spikes/91`, generator 27): Csa, Csb, Csc unless
      the open land is at least 58 % trees (wet coasts keep temperate). Seen in game on
      San Luis Obispo (`local/shots/bl11-slo/`): golden grass hills, chaparral, oak woods,
      dried fields with rail fences. Open: the 58 % rests on one wet sample; it holds
      because every map's box is 6 km (San Luis Obispo's first kilometre alone is 86.6 %
      trees), so smaller boxes, if they come, need the split looked at again; no palms in
      the street props; `biomes.txt` marks boreal, mediterranean and arid `tested=no`
      though each was seen in game, so the app says "not tested in game yet": whether
      the flag means seen in game or played by the owner is the owner's call. Still to
      come: tropical (savanna, wet), subtropical, tundra.
- [x] GL-1 (found 2026-12-02 on Kiruna, spike 83; closed the same day, no fix needed):
      pale ground stand-ins were a moment after a camera jump, while the detailed tile
      streamed in (the same view 20 s later is right, `local/shots/gl1-kiruna/`); on
      Lock Haven the stand-ins beyond 299 m read in their own colours
      (`local/shots/gl1-lockhaven/`). Shot lists should wait longer on their first view.
- [ ] BL-12 fonts for the missing scripts, pinyin
- [x] BL-13 narrow streets: closed without doing it. Owner, 2026-12-02, after playing
      Cork: "I DO NOT think it will actually be possible to make the streets more
      narrow. they are already pretty narrow and traffic has problems with them
      sometimes." Relief comes from less jank (PT-1) and slower town traffic (PT-2).
- [ ] BL-14 rice paddies and terraces
- [x] BL-15 the other locale rows. British Isles first (owner, 2026-12-02, with Cork
      working left-hand): `data/presets/british-isles-town.txt`, locale `british-isles`
      (GB, IE, IM, GG, JE): painted render terraces in many colours, red-brick and
      Georgian terraces with sash windows, pebbledash semis, limestone churches and civic
      buildings, wooden shopfronts, slate roofs at 40 degrees on attached rows, many
      chimneys. Seen on Cork in game (camera shots, `local/shots/cork-irish1/`,
      2026-12-02): coloured rendered terraces, slate roofs (20,215) and chimneys
      (23,246) read as an Irish town on Douglas Street, St Patrick's Hill and round
      Bell's Field; owner (2026-12-02, from the shots): the buildings read much more
      like Cork. Found: a row of narrow, deep houses gets one gable per house facing
      the street (a sawtooth), where a British or Irish terrace runs one ridge along the
      street; to fix with a preset key for attached rows. Fixed 2026-12-03 (job C,
      `docs/spikes/90`, generator 28): class key `ridge=along_row` in british-isles-town
      only; an attached roof with more party wall on its long sides runs its ridge
      across them (25,859 roofs on Cork). Seen in game (`local/shots/bl15-cork-ridges/`,
      before and after sheets `local/shots/bl15-pairs-*.jpg`): one ridge along the rows
      at Bell's Field, Douglas Street and St Patrick's Hill, chimneys on the party walls,
      the end house's gable on the side street. Open: rows are not joined into one roof
      (houses of different depth step their ridges, up to about 1.6 m apart); a row of
      small houses whose outlines do not touch keeps a gable each (the rule is for
      attached houses only); thin party-wall majorities turn too (222 roofs, plus 146
      attached only to a shed or garage); one stunt jump on Cork lost to higher ridges
      in its flight path. Still to come: the locale's
      own road signs (Irish yellow diamonds, British warning triangles; owner's call on
      splitting the locale).
      Mediterranean Europe second (owner, 2026-12-04: "Agreed with the first pick!";
      `docs/spikes/96`, generator 31): the preset `med-europe-town` (plaster in white
      and warm colours, shuttered windows, clay tile at 25 degrees, pale flat roofs on
      apartment blocks, stone and whitewashed churches, pine and evergreen-oak woods)
      and the locale `mediterranean-europe` for ES, PT, IT, GR, MT, CY with white
      markings, the same preset in every biome. Seen in game on Nafplio from the air
      and at street level. Open: no balconies, awnings or domes; the white island
      town is not told apart; Greek building names are not read (the name rule keeps
      Latin letters only); seen on one town; the proposed countries (AD, SM, VA, GI,
      HR, ME, AL) wait for his word. The owner on the pictures, 2026-12-04: "Wow!
      Very good appearance. Instantly recognizable"; then: "It does kind of seem like a
      lot of grass and lawn though." Fixed the same day: a preset can set its region's
      ground looks over the biome's (`ground lawn ...`), and this one sets dry grass in
      built-up land; California keeps its lawns. Seen in game on Nafplio.
      US Mountain West (2026-12-27, `docs/spikes/116`; not built or seen in game yet):
      the preset `us-mountain-town` (siding houses under steep metal and shingle roofs,
      brick and false-front main streets, board and log barns, conifer woods by
      vegetation belt) and the locale `us-mountain` for US-CO, US-UT, US-ID, US-MT,
      US-WY, the same preset in every biome (the row's towns are temperate, boreal and
      arid). New general rule: `forest zones latitude= lapse=`, vegetation belts that
      fall with latitude (100 m a degree here). New tracker status `unseen` (the line is
      in the build, not seen in game), a default taken for the owner to confirm. Open:
      the in-game look on Durango; the arid biome's hot-desert ground in the cold
      northern steppe (Moab to Cody: cacti and Joshua trees, proposal in the spike).
      The preset's rest row types big untyped rural buildings as houses and metal shops,
      where the engine's size rows made 423 of them main-street blocks on Durango.
- [x] BL-19 road-marking colors per locale (2026-12-02, from the locale list in the
      research): a locale line names its style, `markings=us|white` (`roadlook.MARKINGS`):
      `us` (yellow centre lines, the Americas; the default, so every other map is
      unchanged) or `white` (every line white, a dashed centre line), given to the
      central-europe and british-isles locales. GENERATOR_VERSION 23. Seen in game on
      Cochem (white dashed centre, white edges; `docs/spikes/85`); Lock Haven unchanged
      byte for byte. Seen on Cork (all white, the one-way yellow edge gone); Irish
      yellow edge lines and the other locales' styles later.
- [ ] BL-16 light per biome
- [ ] BL-17 garage and bay looks per locale
- [ ] BL-18 snow study, then a winter switch
- [ ] BL-20 people and cars per locale (owner, 2026-12-02: being considered, perhaps
      as a control in the app). Stock models only: the game picks traffic and walkers
      from text lists of stock names (`cargrp.dat`, `pedgrp.dat`, by the zone's
      population type in `popcycle.dat`), which a map could carry its own copy of. A
      European or Irish mix would lean on the stock hatchbacks, saloons and estates
      and drop most pickups, lowriders and muscle cars; walkers the plainer townsfolk.
      Proposed shape, for the owner to decide: a map setting in the app, "People and
      cars: San Andreas mix (default) / local mix", the default keeping the stock game
      (GTA first). First to check: that a map's own copy of those files loads through
      ModLoader, and what the zones already choose. Not started.
- Decided (owner, 2026-12-02): the agreed order stands, BL-7 (the European town) before
  BL-6 (Pacific Northwest).
- 2026-12-04, the coverage tracker as data (owner: "So the issue isn't biomes (besides
  tundra since we need to learn how to handle snow) - The issue is locales. What
  locales are missing? Did our list cover the standard global locales we need?", then
  "Document all of this. A previous session the agent claimed more higher completion
  percentage but I thought there were gaps. We do not want drift across sessions").
  Built: `data/locales/countries.txt` (the 249 ISO 3166-1 codes from the Java runtime,
  and Kosovo), `data/locales/coverage.txt` (every country in exactly one locale row,
  every climate class in one biome row, each with a status; "built" only with the
  build's own line and a spike that shows it in game), `saearth.model.coverage`,
  `tools/coverage_tables.py` and `engine/tests/test_coverage_tracker.py`; the
  tracker's summary and tables are written from the data. The counts that day: 250
  countries and territories; 39 with a locale of their own; 116
  in agreed rows but on the default look today; 88 placed by the gap check for the
  owner to agree; 7 with no towns. Biomes: 4 of 8 built; 23 of 31 climate classes have a
  biome of their own, the other 8 (rainforest, savanna, humid subtropical, tundra, ice
  cap) take temperate. So biomes are not done: besides tundra, the tropical and
  subtropical ones are not built either. The gap check (UN M49 subregions against the
  ISO list): about 30 countries the plan named nowhere, more it named only vaguely
  ("the Balkan coast", "and neighbors"), 88 placed by proposal in all; new rows:
  south-eastern Europe; the Sahel, Sudan and the Horn; Madagascar and the Indian Ocean
  islands; the Pacific islands (split from Australia and New Zealand); Alaska; Hawaii.
  For the owner: every proposed row and placement, and a test place for each new row.


## Biome and locale sessions (owner, 2026-12-03)

Owner, 2026-12-03: "Proceed with A, B, C, and D as suggested. Be sure to log and track
all progress." Four Opus agents, each in its own worktree. The coordinator merges, owns
the shared files (this plan, `docs/STATUS.md`, `CHANGELOG.md`, `KNOWN_ISSUES.md`, the
trackers in `docs/research/biomes-and-locales.md`, `docs/test-places.md` and
`GENERATOR_VERSION`) and runs every in-game check in the smoke copy. Nothing is pushed
without the owner's word.

| Job | Tasks | What | Test places | Spike | State |
|---|---|---|---|---|---|
| A | BL-3, and the BL-4 check | the map's biome and locale shown in the app and changeable there | Lock Haven; Cork for the left-hand notice | 92 | done, merged (89b66a9) |
| B | BL-8 | Nordic and post-Soviet presets and locale lines; the boreal biome seen on Murmansk | Kiruna, then Murmansk | 89 | merged (0846ca7, generator 26; names 5a6edb7, 81f8e47 generator 29); Kiruna and Murmansk seen in game |
| C | BL-15 follow-up | one ridge along a British or Irish terrace instead of a gable per house | Cork; Cochem unchanged | 90 | merged (0f97ba6, generator 28); seen in game on Cork |
| D | BL-11 (Mediterranean), BL-6 | the Mediterranean biome, wet and dry Csb told apart by land cover; the US West Coast preset and region line | San Luis Obispo, Astoria | 91 | merged (318c6e9, generator 27); seen in game |

Shared files, one owner each: `data/locales/locales.txt` (B adds the Nordic and
post-Soviet lines, D the West Coast region line; the coordinator merges both); the biome
choice in the pipeline and `build/glue/farmglue.py` (D); the recipe's locale override
(A).

Done when: all four merged, one Lock Haven build checked byte for byte against 0.8.1,
and each changed test map seen in game.
Done 2026-12-03: all four merged, Lock Haven unchanged, each changed test map seen in
game. What stays open is in the log below and under BL-6, BL-8, BL-11 and BL-15.

Log (newest last):

- 2026-12-03: sessions planned; tracking entry written before the agents started.
- 2026-12-03: the four agents started, each in its own worktree from 35b05cb, with
  private copies of the test maps' data (none writes to the owner's library or game
  copy; none starts the game). Kiruna, Astoria and Lock Haven are copied from earlier
  libraries; Murmansk and San Luis Obispo are downloaded fresh.
- 2026-12-03: the Lock Haven reference for the end check, built from `v0.8.1` in the
  frozen copy (`local/spikes/bl1203/lh-base/`, 18 minutes, generator 25). Against the
  night's Lock Haven build (from 7b406a4): 6,074 files the same, 6 differ, all logs,
  the manifest and stage keys; the game files are identical.
- 2026-12-03: job A handed back and merged (89b66a9; check 2,219 passed, app check 0
  errors). Two Lock Haven builds by the agent: locale central-europe set in the app
  (21 min; eu-central-town, white markings, 1,908 files differ) and set back to
  automatic (20 min; all 3,219 files identical to the generator-25 build). No in-game
  check needed: nothing the game loads changed for a map without the setting. For D's
  merge: `build/mapstyle.py` calls `farmglue.choose_biome` and `preset_for`, so a
  land-cover biome choice must reach the app's automatic value too. Open: `biomes.txt`
  still marks boreal `tested=no` though it was seen in game on Kiruna, so the app
  labels it "not tested in game yet".
- 2026-12-03: job B handed back and merged (0846ca7, generator 26; check 2,225 passed
  after one of job A's tests was changed to add names no real line uses). Locales
  `nordic` (SE, NO, FI, DK, IS, EE, LV, LT; nordic-town) and `post-soviet` (RU, UA, BY,
  the Caucasus, Central Asia; post-soviet-town), both with white markings; an opt-in
  `landuse rest` preset line types the buildings no other rule reached (only
  post-soviet-town has it). Murmansk downloaded fresh and built by the agent from the
  final code (1,041 s; boreal, RU, RU-MUR, post-soviet); seen in game in the smoke copy
  (`local/shots/bl8-murmansk/`, game state 9, no fault): panel blocks of five to nine
  floors in beige, grey and brick, wooden houses at the edge, Cyrillic name boards,
  the boreal woods and the bay. Seen, cause not known yet: a beige haze near the
  ground in two of nine shots (`mur_blocks9`, `mur_small`; weather 1, forced for each
  picture: see 2026-12-04). Kiruna was built by the agent before its last changes, so
  it is being built again from the merge in the frozen copy. For the owner: Norway and
  Finland use yellow center lines but are drawn white with the rest of the locale
  (split or not); AX, FO, GL, SJ and MD stay on the default locale (where they belong).
  Found: zone names on non-Latin maps fall to "Unnamed" where the Overture data has an
  English name, because the Overture conversion keeps only the primary name; sent back
  to job B as a general fix.
- 2026-12-03: Kiruna built again from the merge in the frozen copy (17 min; boreal, SE,
  SE-BD, locale nordic, nordic-town), `local/spikes/bl1203/kiruna-lib/`.
- 2026-12-03: job D handed back and merged (318c6e9, generator 27; check 2,245 passed,
  app check 0 errors). Csa, Csb and Csc take the new `mediterranean` biome unless the
  map's open land is at least 58 % trees (new biome key `wooded=<share>:<biome>`), the
  midpoint of the measured shares: Astoria 84.6 % (wet, stays temperate), San Luis
  Obispo 31.6 % (also measured, never built: Nafplio 29.5, Chefchaouen 24.2, Mardin
  3.9). Region line `us-west` (US-CA, US-OR, US-WA): us-west-coast-town (San Fierro's
  painted Victorian siding, cedar shakes), us-california-town in the mediterranean
  biome (stucco ranch houses, Spanish revival, clay roofs), the desert town in the arid
  biome. The agent fixed job A's app call so the automatic biome reads the land cover
  too. Builds by the agent: Astoria (24 min; temperate, US-OR, us-west, conifers 22 to
  71 % of stand trees) and San Luis Obispo, downloaded fresh (30 min; mediterranean,
  US-CA, us-california-town). Open from the agent: the 58 % rests on one wet sample; a
  green farmed Cs coast could fall under it (inferred); about half of San Luis Obispo's
  houses have flat roofs (the general 80 %-fill rule for pitched roofs meets L-shaped
  ranch houses); its mission is a flat block with a tower; no palms in the street props;
  Astoria's weather (CO-9) still "mediterranean", the owner's call.
- 2026-12-03: in game in the smoke copy (game state 9, no fault in any): Kiruna from
  the merge (`local/shots/bl8-kiruna/`), Astoria and San Luis Obispo from the agent's
  builds (`bl6-astoria/`, `bl11-slo/`). What each shows is under BL-6, BL-8 and
  BL-11. Seen, cause not known: the beige haze near the ground again, in San Luis
  Obispo's `oak_woods` shot (weather 1, forced for each picture, noon: see
  2026-12-04), so it is not the boreal biome's. The "Respect - Lost" box shows on
  Kiruna (the known issue).
- 2026-12-03: job B's place-name fix merged (5a6edb7; check 2,247 passed). Taking
  Overture's `names.common` would have meant new cache contents and every Overture map
  downloading its rows again, so the agent stopped and built a narrower rule: a place
  node whose name has a letter outside the Latin script takes OpenStreetMap's other
  names (`name:<lang>`, `int_name`, `alt_name`, `short_name`, `official_name`) from the
  details answer already cached. Cork's conversion replayed byte for byte; Lock Haven
  and Cochem read Overpass and never use the converter. Murmansk rebuilt (generator
  26 plus the fix): whole map "Murmansk", "Downtown Murmansk", 16 districts instead of
  8. Open: an existing map gets the names only when its place-names answer is made
  again, which the tool never does by itself (converted answers carry no converter
  version; for the owner); suburbs with no English name in OSM stay unnamed (no
  romanization of Cyrillic for zones). Found: five junk zone names ("No8" to "No 58",
  what is left of Cyrillic school names); sent back to job B as a general rule.
- 2026-12-03: job C handed back (agent's Cork build 6,283 s; 880 of 2,826 files differ
  from the night's build, all from the roofs plus the known respect line); seen in game
  in the smoke copy (game state 9, no fault) and merged (0f97ba6, generator 28; check
  2,257 passed). Results under BL-15.
- 2026-12-03: job B's zone-name rule merged (81f8e47, generator 29; check 2,258
  passed): a name whose letters are mostly outside the Latin script no longer makes a
  zone name from its few Latin letters and symbols. Replays of Cork, Lock Haven and
  Kiruna: no name changes. Murmansk (agent's build 4): "Murmansk", "Downtown
  Murmansk" and 6 mapped districts plus 2 invented; the "No..." names and "GloraX"
  gone; findings for left-out place names 23 to 1. For the owner: the zone font's
  sanitizer drops Latin letters with no plain form (o with stroke, ae, sharp s, l with
  stroke): "Tromso" becomes "Troms"; a fold table would fix it but changes Latin
  maps' names (one on Kiruna today).
- 2026-12-03: Murmansk build 4 (the zone-name rule) seen in game, HUD on
  (`local/shots/bl8-murmansk-zones/`, game state 9, no fault): standing in each district
  the game names Downtown Murmansk, Leninsky Administrative, Murmansk, Murmansk
  Northwest, Murmansk State Technical, Oktyabrsky Administrative, Pervomaysky
  Administrative and Regional hospital, as built. The whole-map name outside the
  districts was not seen: the shot list's last stand did not move the player.
- 2026-12-03: the end check. Lock Haven built from the full merge (81f8e47, generator
  29) in the frozen copy, 17 minutes: against the `v0.8.1` reference, 6,072 files the
  same and 8 different, all logs, the manifest, stage keys and the findings files,
  whose only change is the generator number (25 to 29). Every game file is byte for
  byte the same. The sessions are done; nothing is pushed.
- 2026-12-03: the beige haze is older than today: yesterday's Kiruna shots
  (`local/shots/kiruna-boreal-2/`, `grassland`, `bog`) and the Astoria shots of
  2026-12-01 (`astoria-final/air_bridge`) show the same puffs near the ground and over
  water (sheet `local/shots/haze-before-today.jpg`). Cause not known; it looks like an
  effect the game draws, not a model of the build. Which build each of today's in-game
  checks came from: Kiruna 0846ca7; Murmansk job B's branches (generator 26 and 27
  plus the name rules); Astoria and San Luis Obispo job D's branch (generator 25 code
  numbering, D's rules); Cork job C's branch. None was built from the final merge; the
  later merges touch other locales, climates or only names, which the replays and the
  Lock Haven check support but do not prove for those maps.
- 2026-12-04: the beige haze found (`docs/spikes/94`). Owner: "The beige haze is stock
  weather patterns. Either fog or sandstorm I think", "You need to fact check me on
  that", then "Elevation related? The base game has fog like that on my Chiliad
  sometimes" and "It almost looks like clouds intersecting with the ground". Not the
  weather: before every camera picture the plugin's shot mode forces weather 1 (a shot
  list's `weather <id>` line holds only for `hold` shots; the entries of 2026-12-03
  above were corrected to match), and in the game's
  code fog comes only with weather 9 and sandstorm with 19. It is the game's bottom
  clouds (`CClouds::RenderBottomFromHeight`, 0x7154B0): flat cloud sheets at 160 to 190
  m above the game's sea level (higher when the camera is above 200 m), which on the
  stock map touch the ground only on Mount Chiliad. Our inland maps often have ground
  at that height (the datum puts the lowest ground 20 m up): Kiruna 27 % of the ground,
  Graaff-Reinet 18 %, Cochem 5 %, Lock Haven 4 %, Cork none. Seen in game on Kiruna in
  the smoke copy with a new test command, `bottomclouds <0|1>`: the haze is there with
  them on and gone with them off, in each pair of views. A tester on Rural Test saw "a
  lot of Mount Chiliad fog" driving round. Owner's call: leave it (stock), switch the
  bottom clouds off on generated maps, or lift their band above the map's highest
  ground (keeps them seen from above, as over most of the stock map).
- 2026-12-04: owner: "3 is a good idea. That might help some of the weird feeling on
  certain maps". Built (f04306c, generator 30): the build writes `[clouds]
  bottom_base` into `saearth-map.ini`, 20 m above the highest ground the sheets can
  reach (the core, and the ring within reach of the box plus the aircraft margin), or
  nothing when that stays under 160 m; the plugin (`clouds.cpp`) moves the band there,
  each of its five instructions checked first. Seen in game in the smoke copy
  (`docs/spikes/94`): Kiruna built at generator 30 (base 444 m) has its bog and field
  views clear and the sheets below a camera at 560 m; a rural map from the owner's
  library, which he asked to have tested, three road spots hazed before (generator 24)
  and clear after (generator 30, base 290 m). Lock Haven at generator
  30: every game file the same as at 29, its `saearth-map.ini` gains `bottom_base=431`.
  For the owner: the 20 m clearance over the highest ground in reach (superseded the
  same day by the rule over the roads, next entry).
- 2026-12-04: owner: "the cloud sheets are SUPPOSED to exist very high up, such as
  tall trees or mountains"; asked, he chose "High, but mountains reach them". The
  rule changed (399ac6e, still generator 30): the band starts 142.8 m over the map's
  median road height, the stock map's own clearance (its median car path node lies
  at 17.2 m), never below 160 m. Seen in game (`docs/spikes/94`): the rural map's road
  spots clear (base 357 m); Graaff-Reinet's town clear and the sheets cutting its
  mountainsides (base 305 m). Lock Haven: game files the same, `bottom_base=190`.

## Two new test areas staged (owner, 2026-12-03)

Owner, 2026-12-03: "Stage a couple of new areas to test that we haven't done yet." Two
places from `docs/test-places.md` never built before, chosen to try today's rules
somewhere new:

- Nafplio, Greece (37.567, 22.802; Csa; Mediterranean Europe): the mediterranean biome
  outside the US (its open land measured 29.5 % trees, so it should take it), Greek
  place names (the font is bundled), a coast and an old town. No locale for
  Mediterranean Europe yet, so it shows the default (north-eastern US) buildings.
- Graaff-Reinet, South Africa (-32.252, 24.531; BSk; Southern Africa): the list's
  first left-hand map after Cork, the arid biome in the southern hemisphere, a Karoo
  town. No Southern Africa locale yet (default buildings). Driving side set to left.

Staged in a private library (`local/spikes/stage1203/library`, Overture map data,
6 km box, 25 km ring); built from the frozen copy and seen in the smoke copy before
they are called ready. Not in the owner's library or game copy unless he says.

Log (newest last):

- 2026-12-03: both maps created; their data downloading.
- 2026-12-03: both downloads complete (about a minute each, nothing missing); service
  and pickup scans run. Found: `engine maps create <recipe>` keeps only `map_data` from
  a recipe file's settings, so Graaff-Reinet's `driving_side` was dropped; set again
  through `engine switches` (the app's path).
- 2026-12-03: Nafplio built from the merge in the frozen copy (13 min): mediterranean
  (Csa, open land 29.5 % trees), country GR (GR-J), default locale and preset
  (ne-us-small-town), sea, whole map "Nafplio", 23 districts. 3,640 buildings, 1,048
  dropped: about 550 on a road (the old town's narrow streets drawn wider than they
  are; the known narrow-streets issue), 159 across the map's edge, about 300 under 20
  m2.
- 2026-12-03: Graaff-Reinet's left-hand build stopped at the traffic paths: one path
  area (`nodes45.dat`) needs 1,358 navi nodes on the left, the game allows 1,024
  (`local/spikes/stage1203/build-graaff-left-failed.log`). A small Karoo town, not a
  dense city: the path-file route for left-hand traffic (BL-9) runs out sooner than
  Cork suggested, which weighs for the plugin route (BL-9b). Also: the app's general
  words for a failed build ("not handled by the builder yet ... a fault in SAndbox
  Earth") sit oddly under this known limit. Built again on the right to stage it.
- 2026-12-03: Nafplio seen in game in the smoke copy (`local/shots/stage-nafplio/`, sheet
  `local/shots/stage-nafplio-sheet.jpg`; game state 9, no fault): the coast, the
  Palamidi hill and the golden mediterranean ground read well from the air; districts
  named in Latin letters (Downtown Nafplio, Psaromachalas, Vrachateika, Nafplio North).
  With no Mediterranean Europe locale it is a US town: red-brick and clapboard
  buildings, yellow center lines, ranch rail fences along the roads. The beige haze
  shows in the northern aerial view. It is the clearest case yet for the Mediterranean
  Europe locale row (BL-15).
- 2026-12-03: Graaff-Reinet built on the right from the merge (19 min): arid (BSk),
  country ZA (ZA-EC), default locale, the desert town preset, 1,585 buildings (267
  dropped), 30 districts. The whole map is named "Robert Sobukwe Town": that is the
  only town node in the downloaded data (the town's new official name, as far as known;
  the tool follows the data). Seen in game (`local/shots/stage-graaff/`, sheet
  `local/shots/stage-graaff-sheet.jpg`; game state 9, no fault): a desert town in a
  Karoo valley, flat-roofed adobe-style buildings, sandy ground, bare mountains, trees
  along the river; some districts take ward names ("Camdeboo Ward 4"). Both staged maps
  are in `local/spikes/stage1203/library`, built at generator 29; the smoke copy's
  active map is Graaff-Reinet.
- 2026-12-03: copied into the owner's library on his word ("Yes copy them over"): the
  two map folders, and the 50 download-cache entries and 55 cache files they use merged
  into `local/library/cache` (no existing entry changed; the owner's 25 cache indexes
  backed up first in `local/spikes/stage1203/owner-cache-manifests-backup/`). The engine
  reads both as built and current at generator 29. Not installed in his game copy.

## Left-hand traffic: prior art and the first look in Ghidra (owner, 2026-12-03)

Owner, 2026-12-03, after the Graaff-Reinet finding: "Start the prior art research on
left hand driving for this game. You have my ok to download and use a portable ghidra
for windows." This is the start of BL-9b: find out whether anyone has made the game's
traffic keep left before, and count the places in the exe that put a car in a lane.
No plugin code and no game runs in this job. Findings go to
`docs/research/left-hand-traffic.md`.

Ground rules for the reverse engineering (from the project rules): Ghidra works on a
copy of the 1.0 US exe in `local/re/` (never the install's own file); the Ghidra
project, the decompiled text and any bytes from the game stay in `local/` and are never
committed or shipped; tracked files may hold addresses, struct offsets and plain
descriptions of what the code does, like gta-reversed and plugin-sdk do. gta-reversed
stays documentation only.

Log (newest last):

- 2026-12-03: Ghidra 12.2 (Apache 2.0) and the Java it needs (Eclipse Temurin JDK 25,
  GPL with the classpath exception; a separate program, not part of the tool) downloaded
  into `local/re/`, each checked against its published SHA-256. Ghidra keeps its
  settings in `local/re/ghidra-user/`, not in the user profile. The exe copied from the
  install to `local/re/exe/` (14,383,616 bytes, same SHA-256 as the install's and the
  smoke copy's). Auto-analysis started headless.
- 2026-12-03: gta-reversed fetched to its newest commit: nothing newer than our copy
  (2026-11-24) touches car control (`CarCtrl`, `CarAI`, `PathFind`, `AutoPilot`). In
  its source the lane formula (`CCarPathLink::OneWayLaneOffset`) is declared but used
  by no decoded function; the decoded lane-count readers are route finding (whether a
  link has lanes in a direction) and road blocks (how many cars span the road), and
  neither picks a side. All the functions that place cars sideways are still
  undecoded. Tools added: `tools/re/gta_reversed_names.py` (9,686 names and
  addresses from gta-reversed's hook list), `tools/re/ghidra/ApplyNames.java` and
  `LaneCensus.java` (labels the program, then lists every read of the lane-width
  constants and of a car's lane bytes, and decompiles those functions into `local/re/`).
- 2026-12-03: prior art (`docs/research/left-hand-traffic.md` section 2): nobody has
  made SA, III or VC traffic keep left, and no IV or V mod did either; forum answers
  call it "hardcoded". Closest code: Real Traffic Fix (MIT) hooks lane indices inside
  `GenerateOneRandomCar` and `PickNextNodeRandomly`, without changing the side. The
  fastman92 path format would lift the 1,024 limit but is closed source and changes the
  structures our plugin reads (not pursued). re3 not read (taken down). gta-reversed's
  open PR #1540 corrects `OneWayLaneOffset` and matches our own reading of the exe.
- 2026-12-03: the exe labeled and the lane census taken (sections 3 to 5). The 1.0 US
  exe splits many functions into pieces joined by jumps, so plain analysis showed
  `GenerateOneRandomCar` as a stub; fixed by naming before analysis, switching off the
  function-start searches and joining 535 pieces (`SetupAnalysis.java`,
  `MergeSplitChunks.java`). Found: a car's place across the road is (lane offset +
  lane) x 5.4 to the right of travel everywhere; the 26 car-control reads of the lane
  width share one constant (0x858C50) in 8 functions; one more read is the clouds. Also
  a bicycle nudge (6 reads), a turn-by-lane preference (`FindPathDirection`, one
  caller) and the siren pull-over (to look at in game). By BL-9b's rule this is the
  "few, similar places" case: the plugin would point those reads at -5.4 when the map
  is left-hand and the path files would stay two-way. Reading only; nothing patched or
  run in game. Next, on the owner's word: a prototype on Lock Haven, measured as in
  BL-9e.
- 2026-12-03: owner: "Yes. Build the prototype". Built (commit 629eb0d): engine setting
  `lane_mirror`, plugin `lanes.cpp` (33 places checked, then patched all at once;
  re-checked at game init). Before writing it, every one of the 26 reads was read in
  its function: each builds a point beside the line or picks a road edge by distance,
  so the negated width is an exact mirror. Lock Haven and Graaff-Reinet built in test
  libraries of their own from a frozen copy, run muted in the smoke copy with the
  mirror on and off on the same files (`docs/spikes/93`): traffic keeps left with it,
  right without it, 2.68 to 2.69 m from the line either way; off-road sightings no
  more than with it off; Graaff-Reinet builds left-hand (busiest file 612 of 1,024,
  the split needed 1,358). Not tested: turns by lane, sirens, racing, Cork.
- 2026-12-03, later: owner: "As for cork; we should be able to test multiple roads
  here", "Multiple lane roads". Cork built with the lane mirror (busiest path file
  673), and the plugin's cars log now gives each car's slot and lane (d994e54).
  Measured in the smoke copy, mirror on and off (`docs/spikes/93`): Cork keeps left on
  every two-way road, 2 + 2 roads included (driven as 1 + 1); one-way two-lane roads
  swap lanes on Graaff-Reinet and Cork. Off-road: no consistent difference with the
  mirror on across the three maps. Open: a jam at Graaff-Reinet's t1, repeated on both
  first visits with the mirror on and never off (each time the first look point of a
  new game), not explained; lane 0 strays more with the mirror on (no lead to a missed
  read). Turns by lane not measurable from 2 s logs.

## Coasts (owner, 2026-12-01: "work on that fix now")

The sea, first met on Astoria (docs/spikes/80, 81). Done and still to do:

- [x] CO-1 the sea at sea level: Overture's ocean areas as a data source, the datum 0
      with the sea in view, the sea as water covered block by block within the game's
      block list, the ring under the game's ocean, open-sea sides; seen in game
      (generator 19).
- [x] CO-2 bridge trusses mapped as buildings left out (generator 20); the bridge
      driven 2.7 km over the water in game.
- [x] CO-3 the way-out check covers the sea: the check's search and labelling as
      array code (same results), the beach planner capped at 60 tries with a sea;
      Lock Haven unchanged (docs/spikes/81, stage 2).
- [x] CO-4 piers and the buildings on them (done 2026-12-01, docs/spikes/81 stage 3;
      seen in game on Astoria and Lunenburg; generator 21): mapped piers (`man_made=pier`) drawn as
      decks at pier height with supports; a building over the sea stands on its pier
      deck, its floor out of the water (before CO-4 its floor followed the carved sea
      bed; 28 such buildings on Astoria, among them the Cannery Pier Hotel, Buoy Beer
      and the
      Columbia House flats). Everything that reads a building's floor (doors, stairs,
      entrances) must read the deck.
- [x] CO-5 Lunenburg, the second coast: built and seen in game; its broken coast made
      the sea's cover spread within its blocks (docs/spikes/81 stage 4).
- [ ] CO-6 the high span of Astoria's bridge: the deck is flat at about 10 m; the real
      one climbs to about 60 m inside a steel truss over the shipping channel.
- [ ] CO-7 drive the spiral ramp of Astoria's bridge (the test tool's forced speed
      cannot follow it: docs/spikes/81).
- [ ] CO-8 water the sea's quads crowd out: on maps with a long shore the sea can take
      the whole quad budget and inland lakes are dropped (seen offline on Astoria
      without roads); rules to choose exist, the limits are the game's.
- [ ] CO-10 the open sea far out: looking west from Astoria's edge, past the box a band
      near the horizon reads olive (the ring's lowered ground) instead of sea. The game
      draws only a limited number of its own ocean blocks outside the box (70 by
      default; docs/spikes/research-ring-and-shops.md A.4). Either the plugin raises that
      count, as view-distance mods do, or the ring's ground under the sea gets a water
      colour so it reads as sea from afar. Seen in game 2026-12-01 (`local/shots/
      astoria-final/seam_west.png`).
- [ ] CO-9 maritime weather near open sea (decision 0012 names it). Checked 2026-12-01:
      the rule works but only Cfb has a coastal profile in `data/weather/profiles.txt`.
      Astoria (Csb) gets "mediterranean" (sunny 45 of 64 hours), wrong for a wet, foggy
      Pacific coast; Lunenburg (Dfb) gets "continental". The climate class cannot tell
      Astoria from dry San Luis Obispo (both Csb). The wet-Csb split is built (BL-11,
      generator 27) but the weather table reads the climate class only, so Astoria is
      still "mediterranean"; changing the weather table is the owner's call.

## Release 0.8.0 and the owner's Cork play test (2026-12-02, evening)

The owner, after playing Cork (left-hand, British Isles preset, generator 24): "we have
done enough sprinting and I need to work on more tests." Cork is "pretty good"; the
issues are mostly from fitting the game to a dense European city, some general; "the
roads are difficult, but workable." His order: no fixing yet; prepare a release with a
version bump; log the items as known issues; he tests the maps built so far and the
locales.

- [x] Release 0.8.0: version set in the five files, `CHANGELOG.md` entry, the items
      below in `KNOWN_ISSUES.md`, the app's left-hand note corrected (it still said the
      road markings stay as they are). Tagged `v0.8.0` and pushed on the owner's word
      (2026-12-02, night; both checks passed first: 2,146 tests, the app's type check).
      The workflow makes a draft release; he publishes it by hand.

Queue from the play test (his F8 reports 175 to 182 and his words; PT-1 to PT-6 done
in 0.8.1, PT-7 open):

- [x] PT-1 guard rails and barrier ends jutting into the road, "jank" that makes the
      narrow roads harder for traffic (reports 176 at Turner's Cross, 182 near the
      Opera House: rail and parapet ends standing into the carriageway).
      Rule built 2026-12-02, night (`docs/spikes/88`): no rail, parapet, railing or
      abutment in or within 1 m of a driven surface, except at a drop. Seen in game on
      Cork, 2026-12-03, from his own cameras: at 176 the parapet blocks and rail ends
      in the junction and the wall across the South Link are gone. At 182 his picture
      is unchanged: the long guardrail in it stands on the edge of a concrete pad
      between the street and the plaza, above a step down, not across the carriageway,
      and the rule keeps a rail at a drop.
      The owner on 182, 2026-12-03, shown both pictures: "That entire intersection is
      mangled. Traffic lights when there can be no traffic. Spaghetti sidewalks. Zig
      zag guardrails." "Tag as known issue on dense confusing maps. Pittsburgh was
      littered with these." "I don't know if the generator will be able to fix them".
      So 182 is not a rail to cut: it is a known issue (`KNOWN_ISSUES.md`, "Crowded
      junctions in dense cities can come out mangled"; the dense-city item under the
      owner's decisions above). The rail rule itself is done.
- [x] PT-2 town traffic too fast: "it seems like cars spawn driving highway speeds when
      they should not be, in some cases"; "we can also reduce the speed of traffic,
      possibly."
      Fixed 2026-12-02, night (`docs/spikes/88`): the game reads a path node's highway
      bit as 2.3 times the cruise speed, also for a car just created, and our files
      gave the bit to every trunk road; Cork's national roads run through the centre.
      Now a trunk road keeps the bit only above 65 km/h. Seen in game on Cork: the
      fastest car on MacCurtain Street 119 km/h before, 49 after; the expressway and a
      residential street unchanged. Lock Haven's path files byte for byte the same.
      His to decide, not built: a map setting that scales traffic speed (one small
      plugin hook).
- [x] PT-3 (fixed 2026-12-02, night, `docs/spikes/87`: the game's Buildings pool was
      full; a dense map starts at 12,400 of 13,000 and a Burger Shot's interior takes
      1,601. The plugin raises the pool to 18,000. Reproduced in the smoke copy with
      the 0.8.0 plugin; with the new one, one entrance of each of the nine kinds of
      interior on Cork entered with no fault. Needs the new plugin, not a rebuild.)
      Crash walking into a Burger Shot that had no Burger Shot sign. The game's
      own fault, read from his logs (`local/work-copy`, 18:33): reading address 0 at
      0x005381A5, stack 0x0053303E 0x0083C931 0x004061ED 0x0040C9DF 0x0040E2CA, ModLoader
      having just removed imported models at indexes 20000 to 20003 and 384 to 388.
      Inferred, not checked: a model or object loaded as he went in has no model entry.
      Which Burger Shot is not known: his last report before it (182) is at (211, 195),
      the nearest picked Burger Shot (`burger_shot_5`) at (329, 10). Not reproduced.
- [x] PT-4 (fixed 2026-12-02, night, `docs/spikes/88`: a game shop front only on a
      shop that gets an entrance; a pick with no room for a door gives way to the
      next-ranked candidate; a shop that cannot be entered shows its own name or the
      plain label of its kind. Seen in game on Cork, 2026-12-03: from his camera of
      report 177 the board reads "Clothes" where it read "binco"; the replacement
      Binco, 24/7 and Ammu-Nation and a Burger Shot were each walked into with no
      fault. His to judge: the reported shop keeps its yellow board and awning, now
      as a plain clothes shop; "the same kind" was read as the same service.
      The owner, 2026-12-03, on why it reads "Clothes": the shop has no name in the
      map data (its only tag is `shop=charity`), so it shows the plain word of its
      kind. "That's fine for now." Other ways, if it comes up again: a word nearer the
      tag ("Charity Shop"), no board, or an invented name.)
      A Binco front that cannot be entered (reports 177, 178, Blackpool, (73,
      1774)). Most likely a picked clothes shop the build left without a door: Cork's
      build gave 13 picked shops "too little room, no door", one a clothes shop. The
      game's brand front stays on such a shop. Owner's rule, 2026-12-02: "we don't want
      bincos or any other game shops replacing real businesses if they cannot be
      entered." So a game brand front goes only on a shop that gets an entrance; a pick
      left without one keeps the business's own front and sign (and, with the known
      issue of 2026-11-29, the next-best candidate that can get an entrance takes the
      game shop's place).
- [x] PT-5 a parked car spawned half inside a Pay 'n' Spray, stuck in its wall; he got
      in and could not drive it out (reports 180, 181, Shandon, 9 m from
      `pay_n_spray_5` at (127, 594)).
      Fixed 2026-12-02, night (`docs/spikes/88`): no parked vehicle inside or within
      0.3 m of a building, garage, spray bay, stair, wall or pier deck; one that would
      be is left out. Seen in game on Cork, 2026-12-03: no parked car at the Shandon
      bay (one at (120.0, 591.0) on 0.8.0). His to judge: Cork loses 13 of its 456
      parked cars this way (cars are dropped, not moved).
- [x] PT-6 he died and came back stuck inside the stairs outside the police station
      (report 175: the player at (-92.3, 228.7), exactly the restart point `police_1`,
      on the station's front steps). The known issue of 2026-11-29 (respawn points on
      awkward outlines) covers it; a restart point should not stand on steps.
      Fixed 2026-12-02, night (`docs/spikes/88`): a restart point keeps 1 m from every
      drawn solid, stairs included. Seen in game on Cork, 2026-12-03: busted beside
      that station the player comes back at (-92.9, 230.6) and walks away at once (on
      0.8.0: back at (-92.3, 228.7) and no movement in 8 seconds).
- "Cork is a difficult layout" (owner).
- [ ] PT-7 a safe house garage inside another house (owner, 2026-12-02, a playthrough
      of Rural Test on 0.7.10 on another computer, so not this build of the map; "so far
      no real major issues besides the safe house garage spawned inside another house").
      He then said which: "It's definitely a generated garage. It has the slope leading
      up to it since it's on a hill. But it generated halfway inside the house next
      door and is unusable." So it is a built garage (`house_garages.built_garage`, with
      its driveway up the hill), and its ground check against the buildings
      (`_ground_free`, `BUILT_CLEAR_M` round it) let it through, or the garage or its
      ground was moved after the check. Not looked at: the map is not on this machine.
      Goes with the forced-garage issue above. Not reproduced on our Rural Test rebuilt
      at 0.8.0 (generator 24, same downloaded data, 2026-12-02): of 11 safe houses, 10
      get a garage built onto the house and one the open pad; no garage box or driveway
      overlaps another drawn building (checked offline from the build's stored state;
      the same check finds each box fully inside its own garage building, so it does
      see an overlap). Not seen in game.
- The starter house always got a garage, forced in where none fits. Fixed in 0.8.1:
  no garage where none fits, the starter included (spike 88).
- Seen in the report data, not raised by the owner and not checked on screen: zone
  names lose their apostrophes ("Turner s Cross", "Finn s Corner").

## Night of 2026-12-02: the play-test queue as general rules (owner's word)

The owner, the same night: ready for deeper work overnight, with Opus agents beside the
coordinator. What he chose:

- Four agents, one goal each, each in its own worktree with a written end condition,
  proving its rule offline against the stored builds (Cork, Lock Haven, Jinka). No agent
  starts the game; the coordinator runs every in-game check, merges, and sets the
  generator version once.
  1. PT-4: a game shop front only on a shop that gets an entrance; the next-ranked
     candidate takes the place of a pick with no door (hand picks kept and reported).
  2. PT-5, PT-6 and the Jinka bay place point: parked cars, restart points and place
     points never inside a solid thing; one offline audit over the stored maps.
  3. PT-1: no rail, parapet or barrier end in a carriageway.
  4. PT-2: why town traffic is too fast, read from gta-reversed and the path files; the
     path-file part fixed, anything for the plugin written as a proposal for him.
- The coordinator: PT-3 (the shop-entry crash, to reproduce by walking into every
  enterable shop on Cork unattended in the smoke copy), PT-8 (respect for the first
  gang mission), and the garage rule below.
- Safe house garages, decided (PT-7 and the forced-garage known issue): no garage when
  none fits. A house keeps a mapped garage, or gets a built one only where it clears
  every neighbour; otherwise it gets none, the starter house included. How common
  garages are per locale comes later.
- Left-hand traffic: he asked whether that was not already figured out. It is (BL-9 and
  BL-9e, seen on Cork in his play test); BL-9b, the plugin route, stays "later" and is
  not part of this night.
- The night ends with one Cork rebuild with everything merged, a Lock Haven build
  checked as unchanged or explained, and camera shots at his F8 report places.

Found that night, for the owner to decide (pictures in `local/shots/cork-garages/`):
on Cork the garages that read as forced are mapped ones, which the rule above keeps.
The starter's is a shed in the back yard between two houses, 20 m from the door, grass
in front and no driveway; another stands alone in a yard 24 m from its house. A mapped
garage was taken when it is within 35 m of the house, nearer to it than to any other
dwelling, and one line from its open side to a road within 40 m is free of buildings;
no driveway was drawn for it.

Decided by the owner the same night, from those pictures: "what is missing clearly is
the driveway. Make the house and garage more integrated and the forced feeling goes
away." Built (`house_garages.mapped_driveway`): a mapped garage or outbuilding is a
house's garage only where a driveway 3.2 m wide runs from its door to its road's edge
with no building in it, straight out of the door or turned at most 60 degrees towards
the road; that driveway is drawn, as a built garage's is, and the garage takes its
house's wall and roof colours, as a built one does. Where there is no way for a
driveway the house gets a garage built onto it if it is detached, else none. Checked
offline on the stored worlds (`local/spikes/night1202/garages_offline.py`): Cork, four
garages gain driveways of 3 to 10 m and the starter's back-yard shed is no longer a
garage; Lock Haven, its one outbuilding gains a 22.5 m driveway; Cochem, two driveways;
Kiruna, one driveway and one garage gone; Astoria, one driveway and one mapped garage
replaced by a built one. Not built that night: keeping trees and street objects off a
house garage's driveway (the forecourt driveways have that, these do not), and the
garage in the house's own wall texture and roof shape (the known issue "built garages
look plain").

Also his, the same night: the plugin route for left-hand traffic (BL-9b) "can be a
later project".


What the night's first full Cork build showed that the offline proofs had not
(2026-12-03, all in `docs/spikes/88`; rules added, in the night's last build):

- The clearance rule dropped 21 boats at Cork's piers: the boat rule put them under
  the pier decks. Boats now lie beside the deck, their hull 0.5 m clear.
- A hotel's outbuilding was drawn as a garage with a shut door and a driveway, though
  a hotel suite has no garage. Garage footprints are no longer chosen for hotels. Left:
  a pick that turns out to have no reachable door (not a house) keeps the shut garage
  chosen for it before its doors were drawn; one on Cork.
- A 24/7 the player walks into at the street had its awning two storeys above the
  door and its board on the roof (a building on a slope). The awning now hangs over a
  street door drawn 1.5 m or more under the floor, and the board too where the wall
  over the door has room for it.
- The "Respect - Lost" box (known item of 2026-11-29): still at the start of a new
  game on Cork, built with no story. Tried: MAIN set the mission respect total on a
  map without missions too. Seen on the last build: the total is set and the box is
  still there, so that was not the cause; the change was taken out again. Still open.

The night's last Cork build (spike 88, "Cork at generator 25"), seen in game in the
smoke copy with no fault: boats float beside their piers and none is left out; the
24/7's awning is over its street door (its board stays on the roof); the hotel's
outbuilding has its own walls again; a new game and the walk into a Burger Shot work.
Thirteen of 456 parked vehicles are left out, none a boat.

Released as 0.8.1 on the owner's word, 2026-12-03 ("Release and remove the
worktrees"): version set, `KNOWN_ISSUES.md` brought up to date, tagged `v0.8.1` and
pushed. The four agent worktrees and their branches are removed; their work is in main.
The GitHub releases of 0.8.0 and 0.8.1 are drafts until he publishes them (on
2026-12-04 both still were, so the newest download was 0.7.10). 0.8.1 was published
as a pre-release on 2026-12-04 on his word; 0.8.0 stays a draft.

Seen on the way and not changed, for the owner:

- At report 176 one pier of the bridge stub stands on the South Link's edge line, and
  with the abutment gone the stub is open underneath towards the bank.
- Lock Haven has a Burger Shot and a 24/7 that share one door, at (542.5, -194.7)
  (also in 0.8.0; the only such pair found on five maps).
- A shop with its street door under a tall wall (Cork's 24/7 at (-204, 359)): the
  awning is over the door, but the wall over the door has no room for the board, so
  the board stays on the roof edge, far above. A smaller board over the awning or a
  sign that sticks out from the wall would be a new rule.
- The owner-call choices the agents made, listed in spike 88 under each rule (the
  three clearances, cars dropped not moved, the open twin-deck slots, the rail kept
  at a drop, "the same kind" as the same service).

## Decisions waiting on the owner (updated 2026-12-05)

- The 0.8.0 GitHub release is still a draft; 0.8.1 superseded it (publish or delete).
- A rule that puts houses on residential land that has none mapped (found on
  Graaff-Reinet, `docs/spikes/97`: 1,585 buildings and hardly a house; its township is
  open ground). It would help every sparsely mapped place; nothing is planned.
- BL-9c: joining plain pass-through nodes on every map (`merge_pass_through`; no
  build uses it since the left-hand path-file route went).
- The highway-speed rule's two numbers, if they should be other than chosen: 150 m
  before a level junction, and 45 degrees as the turn that makes a junction of two
  fast roads a level one (`docs/spikes/95`). The second half goes past the wording he
  agreed to ("where an ordinary road joins"): the junction that showed the fault
  joins three fast trunk roads, so the rule also counts a junction where a car can
  turn more than 45 degrees.
- The gang editor: he has never tried it and did not know it was there (a folded
  section under the Build panel); whether it should be easier to find.
- A test place for each of the six rows the gap check added (south-eastern Europe, the
  Sahel and Horn, Madagascar and the Indian Ocean, the Pacific islands, Alaska, Hawaii):
  marked to-pick in the tracker. The placements themselves are agreed (2026-12-05).
- What `tested=` means in `biomes.txt` (BL-11); Norway's and Finland's center lines
  and AX, FO, GL, SJ (BL-8); the zone-name fold table; making place names again for
  existing maps; Astoria's weather (CO-9).
- Whether small changes that do not move the script should keep the saves (queue below).
- The backups of the history from before personal place names were removed (two
  bundles in `local/`): delete them or keep them. They must never be pushed.
- The elevation data's licence: `NOTICE.md` says the text was not re-read and has no
  decision note; the repository and its pre-releases are already public.
- Recorded where they arise: the default fuel sign, the pause map's legend words, a
  traffic-speed setting (PT-2), the spike 88 clearances, the second Overpass server
  and TomTom-only roads.

Settled on 2026-12-04: the lane mirror as the left-hand route and no highway speed at
level junctions (both built, generator 31; "Now").
Settled on 2026-12-05: the tracker's proposed placements and rows (all agreed).

Settled since 2026-11-28: the alpha's order (it shipped as 0.7.7); pushing (releases
since 0.7.7 are pushed on his word); BL-7 before BL-6 and BL-1 from Overture's
division areas (2026-12-02).

## Queue for the next work session (from the owner's play test, 2026-11-28)

The owner tested the app and the generated missions by hand and asked for all of this to
be queued. Nothing here is started unless it says so. He picks the order.

Found 2026-12-01 (my Jinka tour; fixed in 0.8.1, docs/spikes/88, checked offline on
Jinka): the place point of a drive-in Pay 'n'
Spray bay (F7 places, `pay_n_spray_1` on Jinka) puts the player on the building's roof,
not in front of the bay door. A general rule for every map: the place point of a bay is
its apron.

Found 2026-12-01 on Astoria (my tour, not yet looked into; pictures in
`local/shots/astoria-tour/`):
- The Columbia estuary is drawn as flat land: the build found no sea ("sea sides none")
  and field covers 65 % of the ground, so the long bridge crosses grass. Coasts and
  open sea are not handled yet (STATUS deferred item 10, which waited for a coastal test
  place; Astoria and Lunenburg are now in `docs/test-places.md`).
  First stage done 2026-12-01 (docs/spikes/81, generator 19, not released): the sea at
  sea level from Overture's ocean areas, the datum 0 with the sea in view, the ring
  under the game's ocean, open-sea sides; seen in game on Astoria (water, swimming, a
  boat, past the edge). Next stages, in order: a fast way-out check that covers the
  sea; buildings and piers in the sea; Lunenburg as the second coast. All three done
  (CO-3, CO-4, CO-5).
- Two tall towers stand beside the long bridge, and a high-rise stands in line with
  the road at its end. Not explained yet; Astoria has no high-rises. With the sea in
  (spike 81) the two beside the bridge stand in the water: they are among the 35
  buildings the build finds in the water, so they go with the buildings-in-the-sea
  stage.
  Found 2026-12-01 in the data: they are two buildings Overture classes
  `bridge_structure`, 61 m tall, at (-1449, 458) and (-1574, 812) by the bridge's south
  end (most likely the truss over the main span, mapped as a building with its height).
  The build extrudes them as solid 61 m blocks. Rule to add (with the buildings in the
  sea): a building mapped as a bridge structure is not drawn as a solid building where a
  road or rail bridge runs through it; the bridge is drawn from the road.
  Done 2026-12-01 for road bridges (docs/spikes/81, generator 20): such a building is
  left out and listed with its reason; a skyway with only a footway inside is kept.
  Rail bridges are not tested for yet.

Waiting to be finished (work done, not yet in his game):

- The plugin built on 2026-11-28 (4655783: no "This map was rebuilt" box in game) is in
  every release since 0.7.0.
- The opening's boxes now stay up 14 s each (opcode 0512, then 03E6). Boxes 1 and 2
  seen in game (spike 73); boxes 4 and 5 not.
- The app fixes of feb1b6d and 4655783 pass the type check only; whether he clicked
  through them is not recorded:
  story switched on by itself, "Build again" before "Play", the wizard coming back to
  its step after the world map, the older-saves note at install.

To do:

- American spelling everywhere a person reads (owner: "american spelling only"). Done
  for the story text and the app's labels; "the neighbourhood" in the mission lines
  done (092ad45). Left: the engine's messages shown in the app (findings,
  build notes: kerb, centre, metres and the like), and a check of every text file the
  game shows. Code names and data keys stay as they are unless he asks.
- Some woodland trees have no collision. Report 141 in the game copy (Castanea, map
  position 1285, -733): the player stands inside a trunk. The build log says all 421,742
  stand trees have trunk collision, so find which trees do not, or whether the collision
  is thinner than or offset from the drawn trunk. A general rule, not a fix for this spot.
  Seen again by the owner on the rural test map, in a dense thicket. A lead, not
  checked: the build log counts trunk collision for the stand trees only; it says
  nothing about the edge thicket (young trees in a strip along the edge of each wood)
  or the trees added from land cover. Check those two groups first.
  The rural sighting is report 143 in the game copy (map position -343, -1491).
  Cause found by reading (2026-11-28; the owner guessed it): it is a rule, not a bug.
  Trees added from land cover get trunk collision only within 30 m of a road or walk
  (`LAND_COVER_COLLIDE_M` in `build/glue/forest.py`); deeper in, trunks are drawn only.
  On the Lock Haven test map that is 21,484 of 29,535 land-cover trees. The owner walks
  into those woods, so the rule is wrong: give every land-cover tree trunk collision,
  measure what that costs in collision size and frame rate, and report it. The edge
  thicket is not the cause as far as read; confirm when fixing.
  Done in code 2026-12-12 (owner again, spike 102: these woods are the ones driven
  through, "it feels like cheating"): the 30 m rule is gone, land-cover trees collide
  as the mapped woods do. Read from a build before the change: 21,467 trees on the Lock
  Haven test map lacked a trunk box (about 0.6 MB more collision), about 153,000 on the
  rural test map. Still to do: a build, the frame-rate benchmark before and after on
  both, and a ride through reports 141, 143 and 195 to 197.
- Mission points inside buildings break missions (owner, York, first mission of the
  story): a delivery to a stadium put the person to deliver to inside the stadium's
  solid building block, so the mission cannot be finished. Rule for every generated
  mission, on any map: nothing a mission needs the player to reach (people, markers,
  vehicles, pickups, the start) is ever placed inside a building's footprint or other
  solid ground object. Place it at a spot the player can walk or drive to, such as the
  side of the building that faces its nearest road. The mission check must also name
  any point that sits inside a building as a problem, for hand-written missions too.
  First in the mission work: a broken first mission stops the whole chain.
  Done 2026-11-29 (docs/spikes/69, part 1): the stadium drop's marker was 2.5 m out
  from a door that is itself inside the stadium's footprint. Every point is now moved
  out of building footprints towards its nearest street, the contact beside a start
  too; the mission check names any point inside a building, for hand-written missions
  too. Checked offline on the dense city map and Lock Haven (no point inside); not
  seen in game. Not covered: solid things that are not buildings (props, walls).
- Red markers stay on dead enemies (owner, in his first gang war and in the defend
  mission). Every script that marks an enemy must take the marker off when that enemy
  dies, as the stock missions do. Check all templates that mark people or cars, not
  only these two. Only the red markers are wrong: the purple gang-member markers of the
  stock gang war behave as they should, so the fault is in the markers our own scripts
  add. Also to confirm from his play: whether a gang war comes in waves as
  the stock ones do.
  Done 2026-11-29 (docs/spikes/69, part 3): every marked enemy loses its marker when it
  dies, and the cleanup takes off every marker a mission made, passed or not.
  Seen in game (Lock Haven, build m69b): takeover and defend markers went the moment
  each enemy died; no marker left after a failed defend (m69a).
- Done (docs/spikes/74, 77): A Pay n Spray that is not drawn (owner, rural test map,
  in the shopping centre): the
  service is there but nothing shows it, where an earlier build removed the whole
  building instead. Neither is right. A Pay n Spray picked at a large building needs a
  visible garage: a stock garage front set against the wall that faces the lot, or the
  pick moved to a spot where one fits. An invisible Pay n Spray was also seen on the
  Cochem test map earlier, so check the rule for every map, and make the build report
  any service that ends up with nothing drawn. The spot is report 145 in the game copy
  (rural test map, map position 1039, 2610).
  Owner, 2026-11-29: "We can probably use our garage combined building technique to
  integrate pay n spray garages into businesses where a standalone one won't fit as
  well." So: a Pay n Spray whose pick is a business building that a standalone stock
  spray garage does not fit beside gets the built-on garage of the safe houses
  (docs/spikes/74), and the build reports any service with nothing drawn.
- Severe hitching after a long time in the game (owner, rural test map, about 50
  minutes into a session, while another map was building): nearly unplayable until he
  saved and restarted. Cause unknown: the stock game, the mod, or the build running at
  the same time. Looked at while it happened: the machine had 15.6 of 32 GB free, the
  build used one of 24 cores and 3.4 GB, the game about 780 MB; the runtime log shows
  no fault and no limit reached. Around the same time his sound crackled, which he puts
  down to Windows and his sound card's driver; a driver fault of that kind can stall
  the whole machine for moments at a time, so the hitching may not be the game or the
  mod at all. Do not spend work on it unless it comes back with the sound healthy.
  After it happened the owner updated DXVK (the graphics
  layer in his game copy) to see whether that helps; the earlier frame-rate figures
  were measured on the older one. To find out: does it still happen on the new DXVK;
  does it happen with no build running;
  and make the runtime log write, every few minutes and in each F8 report, the game's
  streaming memory in use, the pool counts and the free address space, so a slow leak
  or a filling pool shows in the numbers.
- Things in the world that do nothing (owner): the drinks machine inside the 24/7 does
  not work, nor do the arcade machines; and there are no drinks machines outdoors at
  all. His guess, which fits how our script is made: the stock game runs these from
  small scripts of their own attached to the objects, and our script carries none of
  them. To do: find which stock object scripts exist in the user's own script files
  (drinks and snack machines, arcade games, and whatever else is attached to objects
  the maps use, such as pool tables and gym kit), and carry them over at build time
  the way the side jobs are, from the user's own files, never shipped. Then place
  outdoor drinks and snack machines by rule (at shops, fuel stations, stations).
  Stock behaviour, nothing invented. Also likely missing, same cause (owner): street
  food stands such as hot dog stands, with their sellers; place them by rule too (parks,
  squares, busy shopping streets, by stadiums).
- A crash in a gang war (owner, rural test map, 2026-11-28 21:54, during a gang war
  mission that "basically didn't work"). From the runtime log and the loader's dump:
  access violation in the game's own code at 0x004458C4, reading address 0x0E96
  (a near-null pointer plus an offset), called from 0x00446CA6, called from 0x0053C127
  (the game's per-frame update). By the documented layout of the stock exe these
  addresses are in the gang war code: the per-frame gang war update calling the
  routine that creates an attack wave. Not proven, a reading only: the wave looks up
  somewhere to put attackers (road or walk nodes near the fought-over zone) and uses a
  result that is not loaded or not there. First crash of this kind; gang wars had not
  been run in game before today. To do: reproduce on a test map with the unattended
  runner, find which lookup fails (a zone with no road or walk nodes inside or near
  it is the first thing to try), and either give the war what it needs or keep wars
  out of zones that cannot host one. With it: the markers left on dead enemies (above).
  What happened before the crash (owner): a takeover mission told him to take back a
  large district. It sent him to fight a group far in the north of it; he killed them
  and the red markers stayed. The purple territory of the war, and the purple icon
  for the incoming attackers, were far to the south, about a town away. He went to
  find the attackers, and the game crashed the moment he reached them.
  What that points to, to check and not proven: the mission and the game's own gang
  war were about two different zone boxes of the same named district. A district on a
  rural map is many boxes spread over kilometres; the mission places its enemies at
  one and starts the stock war in another. The stock game only ever starts a war in
  the zone the player is standing in, so its wave code may assume the player is there;
  started from afar, it had nothing loaded to place the wave on until he arrived, and
  failed then. Rule to try: a takeover names one zone box, puts its enemies inside
  that same box, and starts the war only once the player is inside it.
  Found 2026-11-29 (docs/spikes/69, part 2): the crash is in the stock enemy attack on a
  zone the player holds (the purple icon), not in the takeover's own war. Its point is
  the zone box's centre at height 10 and its defending group reads three car nodes
  near it without checking them; on high ground or away from roads there are none.
  Reproduced in game on Lock Haven (same address, same stack). Fixed in the plugin: a
  guard puts the point on the ground or the nearest car node first and lets the stock
  code run only when the nodes are there (seen in game: no fault, the attack comes).
  The takeover rule is built as written: one box, its gang on street points inside
  it, nothing of the war before the player is inside. Seen in game: wars off until
  the player was inside the box, then the war held to it, its waves, the zone taken,
  the mission passed. A takeover is never left out of a build when the zones change
  (its gang stands beside the start instead).
- Safe house interiors in a city (owner, dense city test: "safehouse spawn interior is
  wrong for a city"). The room a safe house gets comes from its size by one table for
  every map. A city start should be a city room (an apartment or a hotel-style room),
  not a country house. Choose the room set by the kind of place the house stands in
  (the building class and street kind the generator already has), in every preset.
  Done 2026-11-29 (docs/spikes/74): city, town or country by rule from the building's
  height and class, the ground built on around it and its zone; the starter follows the
  place too (a city starter wakes up in the hotel suite). Garages: the scan now puts
  houses with their own garage or outbuilding first (offline: Lock Haven 1 to 7 real
  garages, York 0 to 8).
- Done (d7d1ad7; the build makes a story itself and the panels say so): A map built
  with missions switched on but no story made (owner, dense city test: a
  114-minute build came out with side jobs and gang districts and no missions, because
  the box was ticked and "Make a story" was never pressed; the app said nothing). The
  build must not let this pass silently. Wanted: when missions are switched on and the
  map has no story, the build makes one itself (medium length) and says so; and the
  build panel shows, before the build starts, what the build will contain: how many
  missions, which side jobs, gangs or not. Until builds are fast this mistake costs a
  whole build, so it comes before polish.
- Fast downloads, safe houses by hand in the app, and only rebuilding what changed: the
  three sections below.
- Saves and rebuilds, said clearly in the app (owner). Every build has its own saves;
  the saves of older builds stay on disk but the game never offers them, so to the
  player they are simply gone. The app says this only in the install confirmation
  (4655783). Wanted: wherever the user changes something that needs a build, the app
  says before the build that the map will start from a new game and current saves will
  not carry over. Question for the owner with it: should small changes that do not move
  the script (a shop pick, a building look) keep the saves? Today any change drops them.
  Done 2026-11-29 (docs/spikes/74): the Build panel says it beside the rebuild estimate
  whenever the map is out of date, and the world map and the house table with every
  house change. The question to the owner stays open.
- Done (spike 73: "Gangs have taken over Lock Haven" seen in game): The story says
  plainly what is going on (owner): the opening states that gangs have
  taken over the city, by name, with the name of the place the player chose (a new
  {city} blank in `data/story/opening.json`, filled from the map's own name, never a
  fixed place). The first mission lines should fit that premise.
- Gang districts: settled by the owner, no change to the rule. Ballas holding most of
  the town is right: CJ is Grove Street, so the story is Grove taking the city back
  and bringing peace. The opening and the mission lines should say so (item above).
- Fuel stations look like fuel stations (owner, after playing six maps: "Fuel stations
  don't look like fuel stations and are often missing gas pumps"; later: "gas stations
  look nothing like gas stations and i think it's fixable", "We should put the business
  name for the station on a tall sign with invented fuel prices" and "There is prior art
  for this in the game so maybe we can borrow that"). Done, spike 75
  (`docs/spikes/75-fuel-stations.md`): every mapped station, picked or not, gets a
  canopy (mapped, the stock stand-in, or a stock one on its forecourt), pumps in the
  stock game's own arrangement on the canopy's islands, a shopfront and a stock pole
  sign by the road with the station's name and invented prices (or the stock sign as it
  is: build switch `fuel_sign_names`). Seen in game on Lock Haven: 6 of 7 stations
  built, 4 with a sign, the rest named findings. The owner picks the default sign look
  (pictures in the spike). A possible later idea of his, not planned (he said himself
  it may be too much): real fuel prices from a data source at build time.

## Story structure, the way the base game paces it (owner, 2026-11-28)

The basic mission loop works in game (owner's test). His direction for the next step:
the script should be slower and more deliberate, structured like the base game, without
being as slow as it.

- Contacts are introduced as characters. Each has a map icon with the letter of their
  name (a contact called Zeke gets a Z). The player goes to the icon for a mission.
- Missions come in chains per contact: do one, go back to the same contact for the
  next. A contact's chain is done before, or alongside, the next contact's opens.
- Some mundane missions at the start, as the base game has: buy clothes, get a haircut
  and the like, using the map's own shops.
- The story it tells, lightly and a little fourth-wall-breaking: CJ is transported to a
  new place; the place is taken over by gangs; he and Grove Street bring it back to
  order. Not serious storytelling, and it stays generated, but the gameplay structure
  is deliberate.
- Still generic: every name, place and district comes from the chosen map.

From the owner's first two or three generated missions (2026-11-28): solid, a bit easy.
Hard to keep track of where one is in the story, for two reasons:

- The save always reads "In the Beginning". A passed mission should give the save its
  name, as the stock game does (the last mission passed names the save slot).
  Done 2026-11-29 (docs/spikes/69, part 5): seen in game that a passed mission sets
  the stock last-mission-passed key to its title; a save and the load menu not looked at.
- Every mission start is the same yellow marker, so it feels like one long mission.
  The contact icons above answer this; each mission should also open and close clearly
  (its title at the start, the stock "mission passed" and reward at the end).
- Difficulty: a little harder, and rising along the chain. Tune by rule, not per map.
- Design call (owner, 2026-11-28): freedom for the user. The tool does not restrict
  where missions happen; schools, hospitals, churches and the like are not blocked, and
  what a user builds is on them. In return the user must be able to change anything the
  generator picked that they find inappropriate, by hand, easily, in the app. The two
  items below are how.
- A different story on request. The owner cleared a map's story, made it again and got
  the same list, unwanted mission included: "the user has zero control" and can be
  stuck with an unfortunate story. The generator is fixed for a map on purpose (rule 8)
  and takes no seed. Wanted: a story number kept with the map, and a "Make a different
  story" action that changes it, so the same number always gives the same story and a
  new number gives another. The same for one mission (the item below).
- Control over single missions in the app (owner: more control than clearing the whole
  list and starting over). The engine already changes and removes one mission and
  keeps such changes when the story is made again, and the MCP tools reach that; the
  app's story panel only has "make" and "clear". Wanted in the panel, per mission:
  remove it, make just this one again (another place, contact or kind), move it in the
  chain, and change its title, reward and time limit.

Built 2026-11-29 (docs/spikes/73). Seen in game on a copy of Lock Haven: the first two
opening boxes, a contact's icon and a Z for the second contact with its help box, the
title and briefing, an errand at the map's Cluckin' Bell passed with the stock
"MISSION PASSED!" and the reward set in the app. Not seen: "MISSION FAILED!" (after a
death the game shows only "Wasted", stock missions too; the other failures were not
run), the last two opening boxes, the other mission kinds again. The owner's own Lock
Haven still has its old story: "Make the story again" in the app (the panel says so).

- Chains per contact: short 3 contacts x 2 missions, medium 4 x 3, long 6 x 4. A
  contact's chain opens the next contact's when it has one mission left (a data
  setting; "when it is done" and "after its first" are the other choices), so at most
  two contacts have work at once. Every mission of a contact shows the contact's icon
  (the table below); each later contact is introduced by a help box when their first
  mission appears, and each contact's first mission opens with a few lines from them.
- The premise: two of the opening's five help boxes and the first mission's lines,
  with the map's own name ("Gangs have taken over Lock Haven. The Ballas hold most of
  it. You and Grove Street are here to bring the place back to order.").
- Each mission opens with its title in the stock story-mission style (bottom right)
  and ends with the stock "MISSION PASSED!" and the reward, or "MISSION FAILED!".
- Errands in the first contact's chain (short 1, medium 2, long 3): eat, a haircut,
  clothes, a tattoo, at the map's own shops, only kinds the build makes doors for. All
  four kinds by default since 0.7.1 (barbers and clothes shops are ordinary shops).
- Difficulty rises along the story by six rows of rules (timers, attackers and their
  weapons, wanted stars, chase speed, drops), the same on every map; the first row is
  already a little harder than before.
- Control: a story number kept in the recipe and "Make a different story"; per
  mission in the app and as engine functions (MCP and CLI): change the title, reward
  and time limit, make it again (other place, kind or contact), move it earlier or
  later, remove it. Changing missions no longer forces a full rebuild. The build panel
  shows the note when a build made a story by itself.


Icons for missions and contacts. The owner first chose letter icons drawn by the tool,
then (same night) preferred generic stock icons for now, with letters only where there
is no other option, and asked for a look at what the game has before settling.
Settled: the table below (owner, 2026-11-28). Built 2026-11-29 as the
table below (docs/spikes/69, part 4; `ICONS` in `scm/storymissions.py`). Seen in game:
every icon of the table except the yellow man and the question mark.

What the game has (looked at, 2026-11-28: the 62 radar icons of the stock icon file,
read from the owner's game copy and viewed):

- Pictures that fit a kind of mission: a truck; a dollar sign; a checkered flag and a
  trophy; a red flag (the stock "enemy attack"); a car (the impound icon); a pistol; a
  police badge shape; a fire; little men in five gang colors, purple among them; a
  question mark; a heart; a wrench; a spray can.
- Letters, drawn for the stock characters: R, S (white), S (red), T (white), T (tan),
  W, Z, C (pink), C (with a blue mark), D, N (the north marker), and the pairs BS, CJ,
  CV, MC, OG, TT. So a single stock letter exists for names starting C, D, R, S, T, W
  and Z only.

By kind of mission, stock icons only, no new art. Decided by the owner (2026-11-28):
the table below. A pistol was first proposed for "collect and lose the heat"; he
turned it down because it reads as an Ammu-Nation and chose the red swirl.

| Mission kind | Stock icon |
|---|---|
| Timed delivery | truck |
| Dealing run | dollar sign |
| Street race | checkered flag |
| Chase | car |
| Collect and lose the heat | red swirl (the stock Triads icon) |
| Defend | red flag |
| Take over a district | the little man in the color of the gang that holds it |
| Anything else, hand-written missions | question mark |

Contacts, when chains per contact are built: the stock letter where the contact's name
starts with one of C, D, R, S, T, W, Z; otherwise the icon of the contact's first
mission kind. Drawing new letters stays the later option if this is not enough.
Built 2026-11-29 (docs/spikes/73): C 12 (pink), D 24, R 34, S 38 (white), T 42 (tan),
W 46, Z 47; an errand without a contact shows its shop's stock icon.

To check before building: the pause map's legend names each icon with the stock game's
word for it, which may read oddly for a new use (the text can be replaced per map);
and that none of the chosen icons has behavior of its own in the game.
Checked (read, docs/spikes/69 part 4): the legend says Trucking, Robbery, Race
Tournament, Car impound, Triads, Enemy Attack, Ballas, Los Santos Vagos and Mystery.
Left as stock: replacing them means overriding stock text keys, which the build
refuses on purpose; the owner decides. No icon has behavior of its own; they sit in
three of the pause map's filter groups, the dollar also shows indoors, and the purple
man is also the stock icon of a Ballas attack on a held zone.

## Dense city test: what a real city does to the engine (owner, 2026-11-28)

One of the owner's goals is to push the limits of the engine. He built the first truly
dense map himself: a large city centred near its university district, the square
reaching the meeting of two wide rivers with downtown towers, two stadiums and many
long bridges; every switch at its default except farmland, off.

Wanted: what this build and his play of it show, analysed and written here for later
work. Not fixes yet. To record once it is built and played:

- From the build: time, counts and what was dropped or left out to stay inside the
  game's limits (buildings, props, trees, water, paths, collision), and every limit or
  budget that was reached, with how far over the raw data was.
- From the game: whether it loads, the runtime log's limits and faults, frame rate, and
  the owner's reports.
- Then, in order of what a player notices most: which limit a real city hits first,
  what raising it would take (plugin limit, smarter merging, level of detail), and what
  cannot be raised on this engine.

### The build half (read from the build log and timings, 2026-11-28; not yet played)

The build finished and stayed inside every hard limit of the game. Nothing overflowed;
what gave way were the tool's own budgets, which thinned the street furniture hard.

Time: 114 minutes on one core, 5.7 GB of memory at the peak. Buildings 32 min (28%),
banks 25 min (22%), streetscape 18 min (16%), writing files 9 min, tiles 9 min. Banks
were 7% on the last dense test map and are 22% here: steep ground with roads on it.

| What | In the data | Built | Limit or budget | Note |
|---|---|---|---|---|
| Buildings | 28,714 | 26,638 | - | 2,076 dropped (7%), each a finding |
| Building placements | 11,397 | 11,397 | 12,400 of the game's 13,000 | 88% of the pool; not thinned |
| Dummy objects | 4,170 | 4,170 | 4,850 of 5,000 (plugin; stock 2,500) | 83% |
| World-cell pointer nodes | about 81,200 | - | 140,000 (plugin; stock 70,000) | over stock, needs the plugin |
| Largest collision tile | 55,502 vertices | - | 65,535 | 85%, the closest hard limit |
| Water | 7 bodies | 225 quads, 771 corners | 301 quads, 1,021 corners | fits; two rivers did not exhaust it |
| Zones | 379 boxes wanted | 243 | 350 | grid coarsened from finer to 150 m to fit |
| Street props | about 20,800 | 7,000 | 7,000 (tool budget) | lamps 5,376 to 1,118; trees 12,238 to 4,449; bins 905 to 55; hydrants 631 to 45 |
| Yard and lot kit | about 6,900 | 3,828 | per-kind caps | poles 3,940 to 1,500; fences capped at 20,000 m |
| Name boards | 6,798 candidates | 380 | map cap | 6,298 left out by the cap alone |
| Parked vehicles | about 9,200 spots | 450 | 450 (tool budget) | car parks 8,954 to 305 |
| All-way stops | 803 candidates | 380 control signs | control cap | 309 left out by the cap |

Roads and ground: 39,535 road pieces; grading moved ground by up to 42 m; 985 grade
separations built, 32 short of headroom; 98 crossings the build could not resolve (its
only high-severity road finding); 757 outdoor stairs, the tallest 60 m with 374 steps.
Findings: 8,438 in all (buildings dropped 2,076, rough road 1,529, building on a road
943, steps at junctions 674).

Buildings were dressed with the small-town preset: heights came from a rule for 87% of
them and from mapped heights or levels for 8%. There is no downtown or tower class, so
the skyline is the thing most likely to look wrong.

What this says, before the play test:

1. A real city fits the game's hard limits with the plugin's raised pools. The first
   things to give are the tool's own budgets for small objects, not the engine.
2. The budgets were sized for towns. At city scale they remove four in five street
   lamps and nearly all bins, hydrants and parked cars, and 94% of name boards. Whether
   they can be raised depends on what the game's pools and frame rate allow, which the
   play test and a benchmark have to answer.
3. Hard limits to watch as maps grow: collision vertices per tile (85%), building
   placements (88%), dummy objects (83%), zone boxes (already coarsened).
4. Build time and memory are the practical wall: nearly two hours, and the banks stage
   scales badly with steep ground. This belongs to the build speed job below.
   (2026-12-15: no longer the wall. The same map builds in 750 s at generator 39 on
   the 24-core development PC; "The speed work is 0.9.0".)
5. A big-city look (towers, a downtown class) is missing from the presets.

### The game half (owner's play and his reports 146 to 163, 2026-11-28)

It loads and plays. The owner: possibly the most impressive open world he has seen in a
game, absurd detail for this engine; and a lot of issues, mostly how the generator
copes with steep grades and the tangled street and highway layout. Navigation is a
nightmare and the overlapping highways are badly broken. His view: rules alone may not
get a city like this right; it may need an assistant going in to hand edit, and nobody
has made a city this detailed without people doing it by hand. Frame rate not measured.

What the report pictures show (positions are in `saearth-reports.txt` in the game copy):

- Highways and ramps (149 to 154): concrete barriers run across the carriageway where
  roads split and merge; a road ends at a huge concrete wall with traffic queued
  against it (153); a barrier down the middle traps cars on both sides (154).
- Stacked roads (147, 152, 160, 161, 163): under and between decks the ground is
  thrown up into mounds that reach the deck above, with large concrete wedges and
  shards where retaining walls and abutments meet; a parking-garage spiral came out as
  loose stacked decks.
- Road against rail (146, 162): a street ends on a track bed at a wall; another runs
  straight into a rail embankment where the real road passes under it.
- A very long building stands across a highway (159).
- Riverside (148): boat-yard props broken up on the gravel bank.
- Street lamps on highway bridges stand at about half height (owner): they look set
  from the ground under the deck, not from the deck. Cause found and fixed in code on
  2026-12-13 (`docs/spikes/104`): the lamp was placed by its model's origin, which is
  at mid-height. Done at generator 36 and seen in game: the lamps stand on the parapet
  (`docs/spikes/107`).
- Downtown from the air (155 to 158): the towers are there and the scale reads as a
  city; they are plain brick and grey blocks with one flat look.

What follows for the work, as proposals for the owner, not decided:

1. Some of this is rule work that helps every city: barriers and walls must never
   cross a carriageway; lamps on a deck stand on the deck; a road that meets a rail
   embankment gets its underpass; ground between stacked decks is not thrown up.
2. Interchanges and stacked roads are where rules run out. This is the case for
   assistant hand edits: the tools need to work at the level of a junction (set which
   road is above which and at what height, remove a ramp, flatten the ground in an
   outline), which they do not today.
3. Each round of fixing needs a look at the result; with a two-hour build that is not
   workable. Fast rebuilds of the touched tiles come first for this kind of work.

## Candidate: landmark remodels with a 3D program beside the tool (owner's idea, 2026-11-28)

Not scheduled; to be designed with the owner. His idea: for major remodels an assistant
works in Blender alongside the MCP tools. Stadiums came out as solid blocks on two test
maps, and the MCP tools can restyle or remove a building but cannot give it a new shape.

What it would take, as understood today (nothing built or tried):

- Out: the tool hands over one building, or a block, with its ground and neighbours for
  context, in an open format a 3D program reads.
- In: the tool takes a remodelled shape back as a hand edit keyed to that building, so
  it survives making the map again (rule 7); the tool's own writers make the game
  files and the collision, and check size, triangle count and textures against limits.
- Looks: stock game textures by name only; no real-world brand marks (standing rule).
- Licences: the open exchange format keeps the core free of GPL code (rule 4); the
  existing Blender add-ons for the game's own model format are GPL and stay optional
  export targets, never a dependency.
- The assistant can see its work through the 3D program's renders, which the MCP tools
  alone do not give it.

The owner has seen assistants do extensive Blender modelling in earlier work, including
small detailed props, with simple blocky styles being the easy case. The game's own
low-polygon buildings are a similar kind of shape, so the modelling half is the lesser
risk; the exchange with the tool is the part to build.
First test the owner has in mind: an assistant models the university
campus on the Lock Haven test map accurately and gets it into the game as a landmark.
Started 2026-12-06, modelling half only (kept untracked in `local/campus/`, as it is a
real place): a group of 32 institutional buildings made in Blender through its MCP
bridge from the map's own outlines, in map metres, each object named by its map feature
id, materials named by stock texture (shown with the owner's own textures), a few hundred
triangles each, seated on the map's elevation with building outlines masked out. Exported
as one glTF file per building plus a manifest (feature id, position, site level, storeys,
textures by name). The way in was built the same evening as decision 0017 (proposed;
`set_building_model`, binary glTF, stock textures by name, collision from the mesh, one
building replaced by its feature id): all 32 seen in game in a private library copy
(docs/spikes/101). Free placement (a landmark that is a point in the map data) and the
user's own textures are the next steps.
With today's MCP tools that can only go as far as looks and heights of the campus
buildings; real shapes need the way out and the way back in described above. Running
the test with today's tools first shows exactly where they stop.

## Candidate: a 3D preview of a built map outside the game (owner's idea, 2026-12-12)

Why: a hand edit can damage a build (ground moved, a model over a road) in a way that
findings, build logs and the 2D map do not show. Today the only way to see a build is to
play it.

Not designed, not scheduled; the owner has no fixed picture of it yet. To settle first:

- What it must show: ground, roads and pavements, buildings (generic and custom) as built,
  for one place at a time (a box of a few tiles), not the whole map.
- Cheapest route to try first: read the build output for a box into the 3D program the
  owner already has connected (Blender). A viewer inside the app is the larger job and comes after, if at all.
  The first step exists: `export_ground_model` writes the built ground of a box (terrain,
  roads, pavements, walks) as a .glb for a 3D program.
- A check beside it, which needs no viewer: compare a build's ground and road surfaces
  with the same map built without hand edits, and raise a finding where an edit moved
  ground or put a model or its collision over a road or pavement.

The game stays the final test.

## Candidate: life on the water, and boat races (owner, 2026-12-12)

Why: on the Lock Haven play test (`docs/spikes/102`, item 1) the owner said docks and
boats are hardly handled, and the place is known for its regatta on the river. He
wants boats with people riding them on the water, a boat-race class of missions some
day, proper dams (this place has a low one that holds a pool; the tool does not handle
dams yet) and docks.

Done first, in code only (not built, not seen in game): boats stand only on built
water deep enough under the whole hull, and a slipway road runs down into the water.

Not designed in detail, not scheduled; order is the owner's. The design note is
`docs/research/water-life.md` (what the stock game does, what the tool reads, the
dam at the test place as built, a staged plan). In short, smallest first:

- A hand-made loop of boat path nodes on one pool, to see in game how the stock boat
  traffic behaves. Every later rule depends on it; it is not known from reading.
- Dams and weirs read from the map data: two water levels meeting on the mapped line,
  a generated body with a crest, the fall drawn, boats kept off it. Costs water
  rectangles and corners, which are near the stock limits on the test place already.
- Boat path nodes by rule on built water wide and deep enough, a switch per map.
- Docks and landings: quays, jetties, breakwaters, boat hire, ferry terminals.
- **Boat races** as a class of generated missions: a course of checkpoints on built
  water, never across a dam, starting at a slipway or pier. Not started; needs the
  steps above and the mission templates.

To settle with the owner before work: whether ambient boats are on by default (GTA
tone: yes on big water, his call), and what a dam should look like when the data
gives only a line.

## Candidate: a look for shopping centres (owner, 2026-11-28)

A big-box plaza on the rural test map came out as one giant red brick building. Easily
changed by hand through MCP, so not urgent; the owner raised a procedural shopping
centre model. Lightest form: a building class for large retail by rule from the data
(a large footprint tagged as retail or supermarket beside a large car park): low, flat
roof, light walls, a glazed front band on the side facing the car park, in every preset.
No brand marks.

Done for the US presets on 2026-12-06 (generator 33, 0.8.5, `docs/spikes/99`): the
classes `bigbox` and `plaza`, the `retailpark` preset line, in `ne-us-small-town`
(also the default look of every country without a locale, so Canada too),
`sw-us-desert-town`, `us-west-coast-town` and `us-california-town`.

**To do: the other locales** (owner, 2026-12-06: "a todo item should be to generalize
it to more locales, ones where this class would show up"). The locales without a
`retailpark` line keep drawing their big stores with their own retail and commercial
wall sets. Where retail parks, hypermarkets and strip malls are common: British Isles
(out-of-town retail parks and superstores), central Europe (hypermarkets and
Fachmarktzentren), Nordic (hypermarkets and furniture stores on the town edge),
Mediterranean Europe (hypermarkets and centros comerciales), post-Soviet (hypermarkets
in panel districts), southern Africa (malls and supermarkets behind their car parks).
East Africa's small towns rarely have them; leave it out unless a test town shows one.
Per locale: a `retailpark` line, the two class lines and wall sets from stock looks that
suit the region (metal-panel retail sheds in Europe, brick and cladding in the British
Isles), name rules in the region's languages if the shop evidence needs them, and the
locale's test town seen in game. Not started; order is the owner's.

## Candidate: buy things at the counter of a 24/7 (owner's idea, 2026-11-28)

Not stock: in the original game a 24/7 has nothing to buy at the counter, only the
machines and arcade cabinets. The owner: "maybe that's something we can add". It
departs from stock behaviour, so it is his to confirm before work starts, and it comes
after the stock machines work. Lightest form: the stock game's own food-counter menu
(as in its fast-food places) reused at the 24/7 counter with a short list of snacks
and drinks that restore health for a price. A switch per map, off by default unless he
says otherwise.

## The assistant (MCP) connection, visible in the app (owner approved the plan, 2026-11-28)

The owner found nothing in the app saying an assistant can be connected. There is no
switch to add: an assistant program starts `saearth mcp` itself. What was missing is
guidance.

Done (engine, in the check):

- `describe_assistant_access` (`api/assistant.py`): the command that starts this same
  engine as an MCP server, the environment a fresh process needs, ready text for an
  assistant's settings (the common JSON and a Claude Code command line), the tools
  grouped and marked when they change things, the read-only variant, and the engine
  functions that are not offered to assistants.
- The safe-house tools (`list_safe_houses`, `set_house_garage`) are offered to
  assistants now; they were missing. 89 tools then.
- Found and fixed: the app's engine and an assistant's engine write the same edit log,
  and two appends at the same moment could give two entries the same number and make
  the map's hand edits unreadable. Appends now take a lock between processes.

Done in the app (type check only; the owner has not clicked through it yet):

- The "Assistant (MCP)" screen (`AssistantPanel.svelte`, a third header button, labeled
  MCP by name as the owner asked): what it is, the two texts with copy buttons, a
  read-only box, example requests with the selected map's name, what an assistant can
  and cannot do, the tool list. A line under the story fold points to it. The library
  list refreshes when the window is used again. README section written.

Left:

- The open folds of a map (story, gangs, build panel) do not reload by themselves after
  an assistant's change; select the map again to see it.
- Still open, found while reading: a map's settings file (the recipe) is read, changed
  and written whole, with no lock, so a change by the app and one by an assistant at
  the same moment could lose one of the two. Rare; fix with the same kind of lock.

## Next world-generation job (owner, 2026-11-28: starts 2026-11-29)

Overture as the main data source. Goal: a new map downloads from Overture files
instead of waiting on Overpass, with OpenStreetMap through Overpass kept as the
fallback, and the test maps looking no worse than they do now.

State (2026-11-29, `docs/spikes/71-overture-downloads.md`, decision 0014 addendum):
- Done: a new map reads roads, rail lines, water, land use and trees, power lines,
  fences and place names from the Overture files (OSM ids kept, generator unchanged),
  and the scenic ring's land cover from ESA WorldCover. The map's source is pinned in
  its recipe (`map_data`); maps fetched before keep Overpass and their ids. Measured on
  Lock Haven: 5,563 of 5,592 road edge ids and every water, land-use and rail-siding
  feature the same as from Overpass.
- Measured: the new test area went from 404 s to 172 s (54 s through the CLI when the
  Overpass slot was free); Lock Haven before 633 s and failed, after 330 s; everything except Overpass now
  arrives in about 40 s. One combined Overpass request remains (building details, shops
  and services, car parks and airfields, flood banks, stations, and a small details part
  for lanes, sidewalks and the like). With a free slot it takes about a minute; tonight
  the server was busy and it took 150 to 310 s.
- Not done then: no game test; the one build from converted data stopped at 76 % (low
  memory, not an error). Done since: every map made after 2026-11-29 is on Overture
  with the WorldCover ring, many seen in game (Murmansk, Nafplio, Graaff-Reinet);
  the remaining Overpass request still blocks a map when the service is busy.

For the owner to decide:
1. May a map be built before the Overpass part arrives (worse until it does: no
   building shop and address tags, no OSM shops, no flood banks, Overture's road
   attributes only)? Needs the build lane's list of required sources.
2. Keep the second public server as the busy fallback? Tonight each try cost 127 to
   242 s and its data was six months old (2026-06-01).
3. The scenic ring from WorldCover instead of OSM: everything known, more woods and the
   sea as water; not yet seen in game.
4. TomTom-only roads in Overture are left out (no OSM id, class unknown); include them?

Owner, 2026-11-29, on the result (docs/spikes/71): waiting a few minutes for a download
is not bad, so the one Overpass request that is left is acceptable and a map does not
need to be buildable before it arrives. Shipping with OpenStreetMap through Overpass as
the fallback and as the source of the details Overture lacks is fine. This job is no
longer a release blocker. Still open for him: whether to keep the second public server
(slow, and its data was months old), and whether to include roads that only Overture's
commercial source has. The build from converted data, the scenic ring from land cover
included, has since been seen in game on many maps.

Comparison the owner asked for (2026-11-29): BeamNG.Earth, the only similar tool he
knows, a streamed whole-Earth map for another driving game (MIT, on GitHub). Read from
its README and its list of sources on that day; nothing of its code was read or used.

- It does not use Overpass for map data at all (only for a search feature).
- Roads, rail, buildings, water, land use and place names: Overture Maps, read in small
  ranges out of Overture's large data files on cloud storage, with a second copy as
  fallback; for a place not visited before, Overture's own map tiles, one small read
  per area, with the files as the stand-in. This is what our Overture work does too,
  from the files.
- OpenStreetMap's own road tags that Overture lacks (lanes, widths, sidewalks, surface,
  speed limits): a ready-made copy of OpenStreetMap as data files, "Layercake", hosted
  by OpenStreetMap US, matched to the Overture roads. Marked optional: without it roads
  keep estimates.
- Things neither carries (railway details and the like): its own small data files,
  rebuilt weekly from the whole OpenStreetMap planet by an automated job in a second
  repository, and served from the project's own host.
- Elevation and imagery from open tile archives, some repacked on its own host.

What this suggests for us, to check before doing anything: the one Overpass request we
have left (building details, shops, car parks, road and rail extras) might be answered
from the Layercake files instead, with no queue. To find out: what Layercake covers
(which layers, which tags, the whole world or not), how fresh it is, its terms, and
whether it can be read by area without downloading large files. Running our own weekly
data builds and host, as that project does, is a bigger step and a running cost; not
proposed now.

Layercake, looked at (2026-11-29, `docs/spikes/71-overture-downloads.md`, last section):
whole planet, OSM ids kept, ODbL, readable by area (measured: Lock Haven's road tags in
2 row groups, 13 MB and 19 s, most of it the file's index); experimental, no written
terms or update schedule, files replaced weekly in place. It has road tags (lanes,
sidewalk, access, layer, surface, speed, width), place names, shops and services, and
building roofs and levels, but no railway, airfield, flood-bank, power or small-things
layer, and not the per-side lane and sidewalk tags, junctions or steps. So it could
shrink the remaining Overpass request but not remove it; not proposed now.

## Next app job (owner, 2026-11-28: with the Overture work, 2026-11-29)

Safe houses by hand, in the app. Today the starter house and a hand-added safe house
can only be set through the command line or the MCP tools; the old test map's hand
house was put in by an agent. Wanted in the app:

- "Make this the starter" on a house in the house table (the `safe_houses.starter`
  setting), and the same as a named MCP tool.
- Add a safe house of one's own by picking a building on the map picture (the
  existing add-a-spot function), and remove it again.
- Safe houses as their own layer in the map view, easy to find: today they sit inside
  the service spots layer among the shops, and the owner could not find one. Each
  house marked, the starter marked differently, garage kind and price on the marker.

Done when: all three work from the app with no command line, take effect at the next
build, and survive making the map again.

Done 2026-11-29 (docs/spikes/74): the Safe houses layer and section on the world map
(starter in green, a price and garage tag on each house), "Add a safe house" by
clicking a building, make the starter, switch the garage, remove or bring back, from
the map; `add_safe_house` and `remove_safe_house` as engine functions and MCP tools;
a hand-added house can be the starter before the next build.

Owner's direction, 2026-11-29, after reading the garage counts (second safe-house job,
docs/spikes/74):

1. Garages on houses. Both allowed: a small garage building beside the house, or
   "adding a garage to the building plus a driveway, if space allows. In neighborhoods
   we can do this" (the large detached houses of the test maps). Not for "more densely
   packed houses, row homes, apartments", nor "hotels and motels": "these should not get
   forced garages". By rule from what the generator knows (class, detached or not, lot
   and street, free ground beside the house facing a road, slope); the built-on garage
   looks like part of the house (same walls and roof), with a driveway to its road.
2. "We need to not use the pad if we can avoid it - I already had a car disappear
   parking in one during a chaotic police chase." The pad is the last resort, after a
   mapped garage, an outbuilding and a built garage; find out why a car on a pad can
   disappear and fix it if it is ours, or say plainly what the stock game does.
3. "If we can't easily handle this algorithmically, then we can just do a best effort,
   still fall back to the pad, and if the user wants they can move the house or use the
   mcp to fix it." A modest rule; moving a house and switching or forcing its garage
   kind possible in the app and through MCP.
4. Tiers: "the starting house should be a lower tier when generated. The user can of
   course manually set this and override it." Larger houses: "swap the interior to a
   nicer home interior, rather than defaulting to the crappy home", so price, size and
   room rise together. The room-by-place rule stays; the tier is added to it.
5. Driveways (owner, the same day): in the starting neighbourhood of the rural test map
   "the houses don't have driveways and have a lot of extra space that could be used
   for this, which would also make it look more lived in." The safe-house garage's
   driveway first; then, if it is a clean extension of the same code, driveways for
   other detached houses of a neighbourhood too (with a place for the parked-car
   rule), within the map's object and pool budgets; never for row homes, apartments or
   commercial buildings.

Done 2026-11-29 (docs/spikes/74, sections 8 to 13): a garage built onto (or beside) a
detached house with a driveway, before the pad; the garage kind per house in the app
and through MCP; the starter of the lowest tier near the start and nicer rooms for big
houses; Pay n Spray bays built onto businesses and a finding when a service has
nothing drawn. Seen in game: a car stored in a built-on garage and back on return.
Not done: the built garage in the house's own siding and roof (it is tinted concrete),
driveways for every house (a budget question), a plugin change for the pad case.

## Next build job (owner, 2026-11-28: with the Overture work, 2026-11-29)

Note of 2026-12-15: this section is the record of 2026-11-28 and 29. Its "today" is
that day's. What came of it is in "The speed work is 0.9.0" and "Rebuilding only what
an edit touches" above: script-only rebuilds in about 35 s, stored cuts for building,
sign and prop edits, the work on several cores, and compiled code for the hot loops.
Not done, deferred by the owner: rebuilding only the tiles an edit touches.

Only rebuild what changed. Today any change means a full build of the map, 15 minutes
or more, even when only the missions changed. The owner: this is very bad for a user
who wants to iterate and tweak; changing scripts should take seconds, and so should
other small changes such as a safe house; "we need to be fair to the user".

- A change to the story, missions, gangs, side jobs, contacts, the starter house, safe
  houses, service picks, pickups, weather or pins rebuilds only the files it touches
  (scripts, text, the small data files), in seconds.
- A change to one building, road or sign rebuilds only the tiles it touches.
- The result is the same, byte for byte, as a full build of the same inputs (rule 8).
- The app says before the build starts how much will be rebuilt.

Done when: switching missions on, on a map that is already built, reaches an
installable build in under a minute, and the output hash matches a full build.

Full builds are too slow as well (owner, 2026-11-28: a dense city still generating
after about an hour; "figure out how we can optimize the generator"; a port to Rust
tempts him but would be a large undertaking). What the recorded timings say
(`local/library/stats/build-times.json`), last dense test map: 2,558 s in all, of which
buildings 781 s (31%), streetscape 401 s (16%), tiles 289 s, files 273 s, models 196 s,
banks 192 s, road surface 108 s. The build runs on one processor core; the owner's
machine has 24. Order to try, measuring after each, output byte-identical every time:

1. Profile the buildings and streetscape stages and fix what the profile shows
   (repeated geometry tests, per-building Python loops that can be done in bulk).
2. Run per-tile and per-stage work on several cores, with a fixed order of results so
   the output does not change.
3. Only then, native code for a hot inner loop that is still slow. Not a port of the
   generator: a rewrite would cost weeks and risk every proven rule.

Bring the owner the measured gain after step 1 and step 2 before going further.

A build must survive an interruption (owner, 2026-11-28). His dense city build had run
about an hour and a half and showed seven minutes left when he put the PC to sleep and
woke it to cure an audio fault. The build was gone: the engine process was still
there, idle, and the map's build folder was empty, so everything had to start over.
Why, found by reading (`engine/src/saearth/rpc/server.py`, the end of the connection
handler): when the app's connection to the engine closes, the engine asks every piece
of work started over that connection to stop. Sleep dropped the connection, so the
build was stopped on purpose. The same happens if the app's page reloads, which in a
dev app is every save of a page file. Wanted:

- A build keeps running through sleep and wake, and through the app losing its
  connection or being closed and opened again; the app picks the running build up.
- A build that does stop keeps the stages it finished, and the next build carries on
  from there. This is the same stored work the fast rebuild needs.
- The app says plainly what happened to a build that ended without finishing.

Where this stands after the night of 2026-11-29 (docs/spikes/70-fast-and-durable-builds.md):

- Interruption: done in the engine and app (a9dbee3). Builds, downloads, scans and
  installs keep running when the app's connection drops or its page reloads; the app
  connects again and picks the running build up; Stop still stops; the panel says how
  a build that did not finish ended (`last_run`). Not tested with a real sleep and
  wake. Decided (owner, 2026-11-29): closing the app stops the engine and the build.
- Script-only rebuild: done for Lock Haven (2c9085a). The world (everything before
  the shops stage) is stored per map (about 1.5 GB) and reused when nothing it read
  has changed; weather, pins, missions, gangs, contacts, side jobs, the starter house
  and start money then rebuild in 47 s, output equal to a full build (see the spike
  for the hashes); York 82 s against 40 minutes. The app says before the build which
  it will be. Still to do: York and the dense city take longer than a minute on that path (their shops, script and
  findings stages); safe-house picks and garages rebuild in full; more cut points so
  a stopped build keeps more; per-tile rebuilds.
- Full-build speed, step A: profiled; two fixes kept with byte-identical output
  (4fcded4: door spacing in the streets stage, cross products). York's buildings and
  streets stages went from 1264 s to 770 s (measured with other work on the machine).
  A third fix (water-exit search) was slower and was taken back out. Step B (several
  cores) not started: the tile loop must first become a function of each tile's own
  inputs.

## Known issues, for users (owner, 2026-11-29)

`KNOWN_ISSUES.md` at the top of the repository is the list a user reads: what is known
to be wrong or missing, in plain words, and how to report something new (a GitHub
issue, with the version, the runtime log and an F8 report). It goes into the zip. Keep
it current: an item leaves when it is fixed and released, and a new known fault goes in
the same day. This plan stays the working record with the detail. The owner expects
users to file issues on GitHub or to tell him directly.

Fixed in 0.8.1 (docs/spikes/88), both first added to that list on his word: a picked
shop with no room for a door gives way to the next-ranked candidate (PT-4); a house
gets a garage only where one fits, the starter house too (2026-12-02 decision).

## Rules that keep this on track

- One agent per goal, with a written end condition. No side investigations: a finding
  outside the goal is written down under "Parked" and left.
- Stock game behaviour is the default answer. If something behaves as the stock game
  does, it is not a fault and gets no agent time. Check what stock does first, in one
  run, before changing anything.
- A question that is the owner's to answer is asked before work starts, not explored.
- Before any in-game work: the owner is not at the machine, or has said go.
- Nothing ties a place to the owner in any tracked file.
- The plan and the docs say what is true now (owner, 2026-12-04: "The plan needs to be
  accurate and docs need to be accurate"). A section that states the current state
  ("Now", "Decisions waiting", "Where things stand", the queues, "Parked",
  `STATUS.md`'s opening, `KNOWN_ISSUES.md`) is corrected the day it stops being true;
  dated log entries stay as records and are corrected only where they were wrong on
  their day. How far biomes and locales are is said only by the tracker (data and a
  test). Audited against git, the code and the spikes on 2026-12-04.

A rule for the game itself (owner, 2026-11-29): an icon on the radar means a place the
player can use, there and then. "Icons are only something we should place for usable
locations. Not every usable location gets an icon, but all icons refer to usable
locations." "If the shop isn't usable then it's not a shop." In the code a shop's icon
comes only from its entrance and a garage's only from its drive-in box, so the rule
holds by construction; the one case that broke it was an entrance placed inside a
building (fixed in 0.7.1: no usable entrance, no icon). Anything new that puts an icon
on the radar follows the same rule. The same goes for the game's shop brands (owner,
2026-12-02): "we don't want bincos or any other game shops replacing real businesses if
they cannot be entered." A Binco, Burger Shot or other game shop front means a shop the
player can walk into.

## Parked (not in work; no order implied)

World generation
- Open faults from play-tests: the queue at one timed four-way; a dead-end sign that
  returns out of place; far tree crowns seen close from the air; dropped-building
  counts on the small-city and northern maps; desert scrub hills without bushes; green
  far trees on the desert map.
- Quays and road tunnels (narrow streets closed by the owner, BL-13).
- Road signs per locale (the building styles are the BL work).
- Yard objects for the desert style. (Cables between the poles: done, spike 76.)
- Power lines (spike 76): a stand-in for the stock pylon (it pops in at 299 m);
  substations seen in game.
- Build speed: builds per region or per building for edits in seconds (deferred by the
  owner, 2026-12-14). Several cores, stored cuts and the tile store are done ("The
  speed work is 0.9.0").

Gameplay, next after the MCP test (owner, 2026-11-28)
- A reliable way to make money: done 2026-11-29 (docs/spikes/72: rewards scaled to
  house prices, income from held districts and houses, the job board, the betting
  shop); the casino not started.
- The in-game proof run of the generated missions (build and test scripts are ready
  in `local/spikes/m68/`; the test commands were built for spike 69, 41c866c: check
  the m68 lists against them first).

Gameplay, later
- Collectibles counted toward completion as in the stock game.
- More lifted activities: gym styles, shooting range, pool, arcade machines.
- Side jobs and missions on by default, after the owner has played them.

Tool
- A "how well will this place play" read when picking an area.
- The elevation licence decision note (`NOTICE.md`: the text was not re-read). No
  installer (the owner does not want one).
- A world larger than 6 x 6 km: research first, no scale shrinking.
- Co-op: last.

## Where things stand

| Area | State |
|---|---|
| World generation, temperate towns | Works on six maps, played by the owner |
| Biomes and locales for the whole world | Not restated here: the counts are in the tracker's summary, `docs/research/biomes-and-locales.md`, written from `data/locales/coverage.txt` and checked by a test |
| Farmland | Fields, hedges, barns, stock ranch fences with stock behaviour |
| Side jobs | Four proven in game on Lock Haven, off by default |
| Missions | Generated chains (spikes 68, 73); a takeover, a defend and an errand passed in unattended runs (spikes 69, 73); the full-chain proof run parked |
| Story places and contacts | Picked by rule; contacts stand at their markers, icons seen in game (spike 73) |
| MCP hand edits | Built; the owner's first use (2026-11-30) lost the server (spike 79); fixed in 0.7.9, replayed offline; spike 60 has no results from him yet (goal A); his assistant connection was set to the 0.8.6 engine on 2026-12-06 |
| App | One flow per map, Setup with add-ons, findings, safe houses, story, gangs, money, the Assistant (MCP) screen, biome and locale |
| Releases | 0.8.6 (generator 34) published 2026-12-06 (pre-release); 0.8.7 (generator 35) tagged 2026-12-12, its GitHub release a draft on 2026-12-13; 0.9.0 (generator 39) tagged 2026-12-15 for a pre-release |
| Build speed | Towns 2 to 4 minutes, dense cities 10 to 15, on the 24-core development PC at generator 39; common edits carry on from stored work ("The speed work is 0.9.0") |
| Saving, garages, SilentPatch | Proven in game |
