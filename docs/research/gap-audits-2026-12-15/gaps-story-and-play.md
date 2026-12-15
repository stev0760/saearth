# Gaps in story and play, as the records describe them

Audit date 2026-12-15 (version 0.9.0, generator 39, "Unreleased" generator 40). Read-only:
nothing was built, no game was started, no tracked file changed. Where this says "seen in
game" it is what a spike records; the author of this note saw nothing in game.

Status words: open (no sign it was done), partly (some of it built or seen), unclear (what
was looked at is named). Size: small (hours), medium (a day or two), large (several days
or new design). Test maps are named as in `docs/test-places.md`.

Sources are short: PLAN = `docs/PLAN.md`, STATUS = `docs/STATUS.md`, KI = `KNOWN_ISSUES.md`,
GLP = `docs/research/gameplay-loop-plan.md`, SP nn = `docs/spikes/nn-*.md`.

## 1. Missions and templates

What the templates offer today (`data/story/templates.json`): ten mission kinds (delivery,
heat "Smash and grab", sabotage, ambush, tour, chase, defend with hold/ped/vehicle variants,
takeover, race, dealing), four errands (eat, haircut, clothes, tattoo) and a finale. Plus
the four lifted side jobs (taxi, paramedic, firefighter, vigilante) and a 12-job repeatable
board.

Kinds the records ask for and the templates do not offer: the four terrain templates (A1),
steal-a-car (A2), a race with opponents (A4), boat races (A5), a stronghold assault as its
own kind (A3, partly). Everything else the "Story structure" section names (contact chains,
mundane early missions at the map's own shops, a Grove retake of a Ballas-held city, rising
difficulty) is built.

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision | In-game look |
|---|---|---|---|---|---|---|---|
| A1 | Terrain templates | Woods ambush or hunt, hillside dirt-bike chase, downed aircraft or stashed package recovery, rural stronghold in the woods. Owner on 2026-11-27: "all 4 of those are brilliant"; offered per map by what the map has. No code: `generate/story.py` has no forest, slope or bike logic. | GLP "Added 2026-11-27: missions that use the terrain"; STATUS 2026-11-27 | open | large (needs forest, slope and track reads into the story places, new objective kinds, bikes) | no (decided); order is his | yes |
| A2 | Steal a car and bring it to a garage | Template listed as proposed; not built. | GLP template table (2026-11-26, "proposed") | open | medium | yes (only proposed) | yes |
| A3 | Stronghold assault | The finale can hold a yard and `defend` hosts at open-ground places (`OPEN_GROUND_HOSTS`), but there is no "assault the largest industrial or landmark site" kind. | GLP template table; `story.py` finale | partly | medium | yes (is the finale enough?) | yes |
| A4 | Race opponents | A race is a time trial against the clock. Real opponents would drive stock cars along the checkpoints; "not tried from a generated script". | SP 68 "Parked" (2026-11-27) | open (no `opponent` in `storymissions.py` or `story.py`) | medium | no | yes |
| A5 | Boat races and water missions | Boat-race class of missions, ambient boats with people, docks, dams: staged plan, nothing built beyond boats standing on built water. | PLAN "Candidate: life on the water, and boat races" (2026-12-12); `research/water-life.md` | open | large | yes: ambient boats on by default? what a dam looks like? order | yes |
| A6 | Template kinds never played in game | `ambush`, `destroy` with several vehicles, the closing line before "JOB DONE", the finale (wreck, ambush, takeover or yard, lose the wanted level, drive home in one mission), a takeover in the middle of a mission, a briefing at the start of every mission (3.5 s a line). Also from SP 69: a war with the takeover's gang killed outside the box; the plugin guard during a real enemy attack on m69b (no attack came). | SP 104 "Never run in game"; SP 69 "Not seen" | open | small to run, unknown to fix | no | yes |
| A7 | Whole-chain proof run | PLAN B.7 "Done when a generated chain plays start to finish with no faults and gives sensible chains on two other maps". Records show the owner played "the first few story missions" on Lock Haven at 0.8.7 ("solid") and a generator 39 build of Bellefonte ("really coming together", nothing about missions). No record of a full chain played on any map. | PLAN B state, "Parked: in-game proof run"; SP 104 | partly | medium | no | yes |
| A8 | Defend attackers start far from the place | Attackers stand on the nearest car node to a 45 m ring; at a yard far from roads that is 140 to 160 m out. In KI. | KI "In the game"; SP 69 "What is left" | open | small to medium | no | yes |
| A9 | Mission points inside solid things that are not buildings | Points are moved out of building footprints and checked; props and walls are "not covered". | PLAN queue ("Mission points inside buildings"); SP 69 | open | small | no | yes |
| A10 | Small leftovers from the first generator | Contact ped is always the male civilian ped type; the next mission of a contact spawns a second ped while the first walks off (a visible double); a business marked "(Closed)" was picked as a contact place and a canyon as a pickup place on the desert map. | SP 68 "Parked" (2026-11-27) | unclear: grepped `storymissions.py` for female, walk off, despawn and `story_places.py` for closed; found nothing that handles them, but no test or later note either way | small | no | yes |
| A11 | "MISSION FAILED!" for the failures that are not death | After a death or arrest the stock game shows only "Wasted" (matches KI; code in b7789ac). The red text for a time-out, a lost protected person or car, or an escaped chase target "was not run". | SP 73 "In game: Failure"; KI | partly | small | no | yes |
| A12 | Stock side activities not lifted into the story or board | Survey says not yet or not planned: burglary, freight train, bike courier, mountain-bike race, BMX stunt challenge, pimping, trucking, quarry, valet, the schools, Blood Ring, Kickstart, triathlon. | SP 58 survey table (2026-11-27) | open (by the survey; some "no" on purpose) | large each | yes: which are wanted at all | yes |

## 2. Story chain and pacing

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision | In-game look |
|---|---|---|---|---|---|---|---|
| B1 | Difficulty is not tuned | KI: "Missions are easy. Defend missions end after few waves and race time limits are generous." Six rows exist (SP 73), same on every map, never tuned by play. Owner 2026-11-29: tune later, "does not want to overcomplicate"; start with race time limits and defend waves. | KI; PLAN "Economy and difficulty"; SP 73 s4 | open | medium | yes: when to tune | yes |
| B2 | When the next contact opens | `one_left` is "the agent's choice", one line of data; `after_last` and `after_first` exist. Listed as open from the story report. | PLAN 1051-1055; SP 73 "Left open" | open | small | yes | yes |
| B3 | Opening boxes 4 and 5 never seen | Boxes 1 and 2 seen; "after about two minutes without input the game's idle camera" took over so 4 and 5 did not show. The text was rewritten since (2026-12-14). | SP 73 s "In game"; PLAN 2099 | open | small | no | yes |
| B4 | The "Respect - Lost" help box at a new game | Still shows at the start of a new game with or without gangs; can cover the first opening box. Tried: setting the mission respect total on a story-free map; not the cause. | KI; PLAN 2026-11-29 and 2026-12-03 ("Still open") | open | medium (cause unknown) | no | yes |
| B5 | Opening's floppy-disk box assumes safe houses with saving | Shown whatever the build's house switches are. | SP 68 "Parked" | unclear: `opening.json` box SAEOP02 is unconditional; no later change found | small | no | no |
| B6 | Recruiting is not taught | Decided in GLP: "the early missions are built to explain it". The first gang mission now gives 12 respect (recruiting works, owner confirmed). No line in `data/story/*.json` mentions recruiting. | GLP "Structure"; PLAN 1079-1081 ("have the early missions say how to recruit ... not built"); grep of `data/story` | open | small | no | no |
| B7 | Contact letter icons | Owner (2026-11-28): each contact has an icon with the letter of their name. Settled (same night, stock icons only): the stock letter for names starting C, D, R, S, T, W, Z; otherwise the icon of the contact's first mission kind. Drawing new letters left as "the later option". | PLAN "Story structure" and "Icons"; SP 73 | partly (by his own settlement) | medium if new letters are wanted | yes: is the settled table enough? | yes |
| B8 | Icons chosen for generator 5 templates | Finale 38, sabotage 55, ambush 19, tour 51: the owner did not choose them. | SP 104 "Changed without the owner's word" | open | small | yes | yes |
| B9 | Pause-map legend words | Mission and contact icons show the stock words (Trucking, Robbery, Race Tournament, Car impound, Triads, Enemy Attack, Ballas ...). Fixing means overriding stock text keys, which the build refuses on purpose. | PLAN 2026-11-29; SP 69 s4; KI | open | medium | yes | yes |
| B10 | Mundane missions at the start | Owner: "some mundane missions at the start". Built: 1, 2 or 3 errands (short, medium, long) in the first contact's chain, only for shops the build has doors for. | PLAN "Story structure"; SP 73 s3 | closed, listed for completeness | | | |

## 3. Text

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision | In-game look |
|---|---|---|---|---|---|---|---|
| C1 | No verdict on the rewritten lines | Text of all three story files was rewritten on 2026-12-14 after his review. His 2026-12-15 play of Bellefonte said nothing about the text. He said before that some lines "read as machine writing" and that he would revise by hand. | SP 104; PLAN 2026-12-13 and 2026-12-15 | open | small, his edits | yes (his pass) | yes (reading them in context) |
| C2 | Lines borrowed from the base game | SP 104 lists this as an open ruling (first box starts with a CJ line from the base game; lines named Tenpenny and Sweet; `opening.json` said "our own words"). Since then `docs/story-writing.md` (2026-12-14) says one is kept on purpose ("Aw shit, here we go again") and no others; `data/story/*.json` has no "Tenpenny" now. | SP 104; `docs/story-writing.md`; grep | partly (rule written; whether he accepts the kept line is not recorded) | small | yes (confirm) | no |
| C3 | American spelling in what the game and the app show | "Left: the engine's messages shown in the app (kerb, centre, metres) and a check of every text file the game shows." | PLAN queue "American spelling everywhere" (2026-11-28) | unclear: not re-checked here beyond `data/story` | small | no | no |
| C4 | Story text is English on every map | By design ("English story text, stock gameplay", `research/biomes-and-locales.md`). Place names in unsupported scripts are Latin letters (KI). Listed so it is a decision, not a surprise. | biomes doc; KI | by design | | yes only if he wants other languages | no |
| C5 | A line that overruns loses a name | With ordinary names 10 of 520 patterns with blanks fall back to a kind word; longer names cut more. | SP 104 | known limit | small | no | no |

## 4. Rewards, difficulty and economy

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision | In-game look |
|---|---|---|---|---|---|---|---|
| D1 | Generator 5's reward and wanted-level changes | Base pay of `heat` 200 to 250 and `race` 300 to 350; `destroy`, `ambush` and tour stops pay on their own (150 a step, 500 in the finale); finale base 1,000; a delivery's pickup gives a wanted level from the third difficulty row; the chase car's class rises with the rows; job board also offers sabotage, ambush, tour; `heat` is "Smash and grab" with a third objective. "His to keep or change." | SP 104; PLAN 2026-12-13 | open | small | yes | yes |
| D2 | Errands pay a full mission's reward | "The owner may want errands to pay less." | SP 73 "Left open"; PLAN 1053 | open | small | yes | no |
| D3 | Income rates | Every house owned pays about 26,000 an hour on Lock Haven "which may be generous"; whether the starter house pays (it does not); districts pay a quarter of the cheapest house a day at full territory; a job pays 5 % of the cheapest house. Owner: "balanced enough to be fun". | PLAN "Economy and difficulty"; SP 72 s6-7 | open | small (data) to medium (tuning by play) | yes | yes |
| D4 | The casino | Not started. Betting shop is built (stock betting screen, a $5 bet won, seen). Casino games (blackjack, slots, wheel) call routines inside the stock main script by absolute address, so they need those routines carried over (the way `scm/lift.py` did for side jobs). Owner: betting shop first; casino a per-map choice (full casino or only betting shops), placeable by hand; dice icon. | PLAN "Money without cheats"; PLAN 1041; KI "The casino is not in yet"; SP 20, 72 | open | large | yes: per-map choice details; icon | yes |
| D5 | Paid work never seen to the end | "Not seen in game: a work job played to the end and paid; the district pickup collected." | SP 72 s7 | open | small | no | yes |
| D6 | Betting and job-board icons | Betting shop uses the stock casino dice (25), the job board the dollar (52), shared with dealing missions. | SP 72 s7; PLAN 1054 | open | small | yes | no |
| D7 | Older maps lack a betting shop | A map whose services were scanned before 0.7 needs a rescan; with `betting` on and no pick there is no door (the build log says so). | KI; SP 72 | open (by design) | small | no | no |
| D8 | Rewards of stories made before the economy work | A story made earlier pays by the old rules until made again. | SP 72 s1; SP 73 | by design | | no | no |
| D9 | Wanted level in missions | The six rows set wanted stars (2 to 4) for `heat` and from row 3 for a delivery pickup; nothing else about wanted levels is open in the records. | templates.json; SP 104 | see D1, B1 | | | |
| D10 | Weapon economy | Ammu-Nation sells every tier by default and a new game starts at $500 (recipe settings). Nothing open in the records except the completion rewards (G1). | STATUS 581; SP 20 | closed | | | |

## 5. Gangs and territory

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision | In-game look |
|---|---|---|---|---|---|---|---|
| E1 | The gang editor is hard to find | Folded section "Gangs and their districts" under a map's Build panel in the Library, shut by default. "He has never tried it and did not know it was there." Whether it should be easier to find is his call. | PLAN 244 state, "Decisions waiting" | open | small | yes | no |
| E2 | The plugin's guard for the stock gang-war crash | It changes one call in the game's own code, only when the road points an attack needs are missing. "Stays in" as the default "until he says otherwise." Seen to work in game. | PLAN 2026-11-29 "Still open"; SP 69 | open decision | none | yes (confirm) | no |
| E3 | Rural and extra gang slots | Proposed: the spare slots give biker or backwoods characters for small towns. Only slots 0 to 2 take part in wars and turf colors (`gangs.json`); slots 3 to 7 are stock gangs with "wars": false, 8 and 9 spare. Nothing built. | GLP "Rural gangs (proposed)"; `data/story/gangs.json` | open | medium | yes | yes |
| E4 | Gang holders are by one rule | Residential boxes go to the Ballas, industrial to the Vagos, the player's gang holds the start box and touching boxes of its kind. Owner settled it ("no change to the rule"). Hand painting is per zone box or district. | PLAN 2276-2279; `gangs.json` | closed (listed so the rule is on record) | | | |
| E5 | Zone-level facts not played | Gang war waves, takeover and "the zone taken, the mission passed" are seen in game on Lock Haven. Not seen on any other map; a map with few zone boxes or no residential land is not recorded. | SP 69 | unclear | small | no | yes |

## 6. Houses, garages and saves

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision | In-game look |
|---|---|---|---|---|---|---|---|
| F1 | A save does not survive a rebuild or an update | Plugin keeps `saearth-saves/<map>/<build>/`; a rebuilt map starts a new game, older saves stay on disk and cannot be loaded. Owner (2026-12-13): "I don't want to lose saves after upgrades happen"; he expects it to be complex and possibly unstable. Deferred until after the Rust work; "nothing designed yet": what a save holds that a rebuild moves (mission numbers and flags, the player's place, owned houses, collectibles, zone holders, parked cars) must be listed first. The Rust work is done (0.9.0) so it is now unblocked in principle. | PLAN 339-346; STATUS 70; KI | open | large (design first) | yes: go-ahead and acceptable instability | yes |
| F2 | Which small changes keep the saves | Measured in 0.9.0: a weather mix change, a new pin and a reviewed finding keep the save build id; a mission title edit gives a new one (`SAVE_NEUTRAL`, `rebuildplan.py`). His question stays open: should a shop pick, a building look or a text edit keep saves too? | PLAN 2057-2067 "Decisions waiting"; SP 105 | partly | small to medium | yes | yes |
| F3 | Built garages look plain | Tinted concrete, flat roof, not the house's own walls and roof. 2026-11-29 he said tinted concrete is good for now; a later gap remains for "the garage in the house's own wall texture and roof shape". | KI; PLAN 1965; SP 74 s8 | partly | medium | no (he accepted for now) | yes |
| F4 | Garage doors on built garages are little tested | "If the door of a safe house garage or Pay 'n' Spray bay does not open or close for you, please report it." Door seen to work in the spray bay and one built-on garage; the stored car coming back out, a city room, the country room SVCUNT and removing a house were not seen. | KI; SP 74 "Not done"; SP 77, 79 | partly | small | no | yes |
| F5 | A hut in the yard can still cost a house its garage | 3 of 7 houses on a savanna test map; a fix tried offline only. A garage generated halfway inside the next house (owner, 0.7.10 on Rural Test) was not reproduced at 0.8.0. | PLAN 104-106, 1894-1908 (PT-7); SP 98 | open (PT-7 unreproduced, not closed) | medium | no | yes |
| F6 | Cars left on an open pad can vanish | A pad garage with no walls closes when the player is 70 m away; a car reaching into it is removed. Chosen fix: avoid pads (built garage). The plugin option to keep such cars was "untested, not done". Houses without any garage keep the pad, flagged. | SP 74 s10; SP 53 s4 | open (mitigated) | small to medium | no | yes |
| F7 | Safe house rooms by place class | City, town and country rooms are chosen by rule; "most safe house rooms were matched without being seen in the game" (KI). Only SVLASM, SVSFSM, SVHOT1 were looked at. | KI; SP 74 "Not done" | partly | small | no | yes |
| F8 | Mansion room as a top tier | "Deferred; gameplay first; a user can customize a map." | PLAN 2026-11-29 | deferred by owner | medium | no | |
| F9 | Driveways for other houses | "This gets too complicated for not a lot of gain." | PLAN 2026-11-29; SP 74 s13 | deferred by owner | large | no | |
| F10 | Garage on a lot beside a house with no garage building | Rejected: it adds a building the map data does not have. | SP 74 "Not done" | deferred by owner | | no | |
| F11 | New-game start | A new game wakes the player at the starter house ($500 default), five help boxes, a premise. Nothing else is open in the records except B3, B4, B5. | `opening.json`; SP 73 | see B3 to B5 | | | |

## 7. Pickups and collectibles

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision | In-game look |
|---|---|---|---|---|---|---|---|
| G1 | Reward weapons for completed collectible sets | "Proposed rule (not built, owner's call)": the script watches the stat against the map's total and creates the stock reward set at the player start or a safe house. STATUS had "stock reward weapons at the player start until safe houses exist". No code (`scm/pickups.py` has no set reward). | SP 25 "Owner questions" 1; STATUS 2026-11-26 | open | medium | yes | yes |
| G2 | Collectibles in the completion percentage | Owner 2026-11-28: "Collectibles count toward a map's completion total as in the stock game." Built: counters with the map's own totals and a bonus at the map's total (seen: "1 OUT OF 25"). Spike 58 says the pickups "do not call `PLAYER_MADE_PROGRESS`", "adding them is one line per kind once the owner confirms". Our compiled missions award 1 each; the lifted jobs their stock points. Not found in code or later notes. | STATUS 1157; SP 58 "Progress total"; `scm/storymissions.py` line 1462 | unclear: grepped `scm/` and `build/` for progress; the pickup writer has none | small | no (he already said yes) | yes |
| G3 | Stunt jumps: few survive | Lock Haven 6 of 36 (19 were roof-line crests in the elevation data); Bellefonte 20 of 48; Cork lost one to ridges. The scan should fly jumps on the built ground ("planned when map assembly moves into the engine"); until then the world map shows jumps the game does not have. Owner question 3 (replace or keep identical) unanswered in the records. | SP 25 "Not right yet"; SP 46; PLAN 1376 | unclear: no commit found that changes the scan to built ground | medium | yes (question 3) | yes |
| G4 | Hidden vehicles vs parked cars | Hidden vehicles take only what the 450 parked vehicles leave (50 car generators). Question: should hidden vehicles come first? | SP 25 "Owner questions" 2 | open | small | yes | no |
| G5 | Spray tags | All "easy"; 13 under-bridge tags have no built wall; the stunt ramp is a single slope (a plank). | SP 25 "Not right yet" | open | small | no | yes |
| G6 | Pickups across other maps | Pickups were seen in game on Lock Haven; later maps show counts only. | SP 25, 46, 49 | unclear | small | no | yes |

## 8. Police and respawn

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision | In-game look |
|---|---|---|---|---|---|---|---|
| H1 | Left-hand maps: police road blocks and a long drive | "Not tried yet on the left: police road blocks and a long drive by a person." | KI "Driving on the left is new" | open | small | no | yes |
| H2 | Police by zone | Decided: stock behavior, city level in main-town zones and countryside level (ranger, sheriff, no ambulance or fire engine) in outlying zones; data only. Not recorded as seen in game on a rural zone. | STATUS 1011; SP 40 | partly | small | no | yes |
| H3 | Custom police lettering | "A possible later extra": repaint from the user's own files at build time. | GLP "Police and flavour"; STATUS 881 | deferred | medium | yes | yes |
| H4 | Restart points | Hospital and police restart points keep 1 m from every drawn solid (fixed 0.8.1, seen on Cork). The older note that the door-finder fallback should get the same check is covered by that rule. | PLAN PT-6; PLAN 920 | closed | | | |
| H5 | A "Mission failed" box on death | Stock shows "Wasted" only, as KI says; see A11. | KI | by design | | | |

## 9. After the story

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision | In-game look |
|---|---|---|---|---|---|---|---|
| I1 | No ending beat | GLP: "the last stronghold ends the story with a credits joke and the sandbox stays open". The finale has a victory objective ("Drive back to ...") and an outro line; no credits joke, no sign of what the game does next, and nothing changes in the world after it. | GLP "Structure"; `templates.json` finale | partly | small to medium | yes (what the ending is) | yes |
| I2 | What a player does once the chain is done | Records offer the job board (12 repeatable jobs), income from houses and districts, side jobs, betting, collectibles and the sandbox. Nothing rewards finishing (no unlock, no new content). "Make a different story" works only outside the game, in the app. | PLAN "Money without cheats", "Economy"; SP 72, 73 | partly | medium (design) | yes | yes |
| I3 | "How well will this place play" read | Parked tool item for picking an area. | PLAN "Parked: Tool" | open | medium | yes | no |

## 10. Deferred content

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision | In-game look |
|---|---|---|---|---|---|---|---|
| J1 | Girlfriends | "Deferred" by the owner. Stock threads (`GFINIT`, `gf_date`) are story state; the "date running" bit is left out on purpose. | GLP 2026-11-26; SP 58 survey; SP 56 | deferred | large | yes | |
| J2 | Co-op | Last; design constraints recorded (state in script variables, stable ids, deterministic missions). GPL code not copyable. | GLP "Co-op"; `research/coop-multiplayer.md` | deferred | large | yes | |
| J3 | Radio and audio | The records plan nothing for stations, music or sound beyond a radio-host contact persona and runs being muted. Nothing to list as open. | grep of PLAN, STATUS, KI, GLP | not in the records | | yes if wanted | |
| J4 | Bars have no use | Owner 2026-11-27: "give them one"; the stock dancing and other minigames to draw on. Survey: dance, basketball, lowrider and blackjack call into the stock main by absolute address (not liftable as they are). | GLP "story places, minigames"; SP 58 survey | open | large | yes | yes |
| J5 | Stock features promised in the records (one line each; another audit covers them) | Mod garages ("an update soon", 2026-11-30, service picked, never built); gym fighting styles and the Ammu-Nation shooting range ("next", SP 58, 2026-11-27); gym machines, pool, arcade, vending machines, food stands, drinks machines (small object-brain lift, PLAN 2026-11-28, KI "do nothing or are missing"); buying at a 24/7 counter (owner's idea 2026-11-28, switch off by default, his confirm first); barber and tattoo variety, one marker `BARBERS` and `TATTOO` for all (owner 2026-12-15); outdoor food stands by rule. Status per the records: all open. | PLAN 1017, 2190, 2651, 21-49 (2026-12-15); SP 58; KI | open | | see PLAN | |

## 11. Decisions waiting on the owner (this area)

1. Difficulty: when to tune, and from which of his plays? Is the six-row rise acceptable until then (B1)?
2. Which generator 5 changes does he keep: the base pays, the finale's 1,000, the wanted level at row 3, the extra job-board templates, the four new icons (D1, B8)?
3. Should an errand pay less than a mission (D2)? Are the income rates (26,000 an hour from houses) too generous, and should the starter house pay (D3)?
4. Casino: per-map choice and how it is placed; is the large work (carrying the stock routines over) wanted before other stock features (D4)? Dice icon for both?
5. Do the betting shop and the job board keep icons 25 and 52, the latter shared with dealing missions (D6)?
6. When does the next contact open: `one_left`, `after_first` or `after_last` (B2)?
7. Are the stock words in the pause map's legend acceptable, or should the build override the stock text keys (B9)?
8. Is the contact icon table (stock letters C D R S T W Z, otherwise the mission kind's icon) enough, or should new letters be drawn (B7)?
9. Does he accept the one kept base-game line in the first opening box, and when will he do his own pass on the rewritten text (C1, C2)?
10. Save upgrader: go ahead now that the speed work is done, and what must a save keep? Should small non-script edits (a shop pick, a building look, a text edit) keep saves (F1, F2)?
11. Weapon rewards for completed collectible sets: build the proposed rule (G1)? Hidden vehicles before parked cars (G4)? Replace dropped stunt jumps or keep the world map identical (G3)?
12. Ending: what is the story's last beat, and does anything unlock after it (I1, I2)?
13. Which of the unbuilt templates is next: the four terrain kinds (decided, order his), steal a car, an assault, boat races (A1, A2, A3, A5)? Are ambient boats on by default?
14. The plugin's gang-war guard stays in as the default (E2)? Rural gang slots (E3)? Should the gang editor be easier to find (E1)?
15. Girlfriends, co-op, custom police lettering, bars' use, stock activities from the survey: any of them for a near release (J1 to J5, H3, A12)?
16. Does he want opponents in street races, or is a time trial enough (A4)?

## 12. Closed since it was noted

Older notes call these open; the later record or the code shows them done.

- Recruiting never opens: the first gang mission in play order gives 12 respect (`templates.json` rules.respect, af24421); in game 0.0025 at a new game, 12.003 after the mission (SP 88); the owner recruited a three-man gang on 0.7.10 (PLAN 1066).
- Red markers staying on dead enemies: every marked enemy loses its marker; seen in game (SP 69, m69b).
- The gang-war crash at 0x004458C4: reproduced and guarded in the plugin; seen with no fault (SP 69).
- Mission points inside buildings (York stadium): points are moved out of footprints and checked for every mission, hand-written ones too (SP 69; offline only, not seen in game).
- "The save always reads In the Beginning": a passed mission sets the stock last-mission-passed key to its title (seen; the save and load menu itself were not looked at).
- Every start is the same yellow marker, no title or end: contact icons, the title in the stock mission style, "MISSION PASSED!" with the reward (seen, SP 73).
- A different story and control over single missions: story number in the recipe, "Make a different story", per-mission change, make again, move, remove (built; SP 73).
- A build with missions on and no story passes silently: the build makes a medium story itself and says so (d7d1ad7).
- No economy beyond cheats: rewards follow the map's house prices, house and district income, a 12-job board, a betting shop (SP 72; seen except as in D5).
- Premise not stated: "Gangs have taken over {city}" opens the game (seen); wording rewritten since.
- Starter house garage forced in where none fits; garages integrated with driveways (0.8.1; PLAN 1909, 1951-1960).
- Safe house room "wrong for a city": rooms by place class (SP 74, partly seen, see F7).
- Pay 'n' Spray never invisible; barbers and clothes shops usable; the barber crash (owner: "confirmed haircuts work").
- An errand left out when no shop was within 2.5 km: errands now go to the nearest shop however far (ee95215).
- "Mission failed" missing after death: confirmed as the stock behavior (Wasted only).
- Collectible totals "1 OUT OF 25" with the map's own counts: seen in game (SP 25), as far as the counters go.
- Restart point on stairs (PT-6) and a parked car inside a Pay 'n' Spray (PT-5): fixed 0.8.1, seen on Cork.

## 13. Not checked

- No game, build or app was run; every "seen in game" is a spike's claim.
- `local/reports/1` to `7` (the owner's numbered F8 reports): only skimmed. They are position and picture logs from 2026-11-24 on; nothing in the part read is about story, economy or gangs.
- The long biome, locale, dense-city, MCP, app and build-job sections of PLAN (lines 1083-1797 and 2422-2913) were only scanned by heading; they belong to the other audits.
- Spikes 20, 32, 37, 53, 56, 58 and 74 were read in part (the sections quoted). Spikes 47, 54, 62 and 88 were searched, not read through.
- The plugin source (`plugin/`), the app's story panel code, `scm/storymissions.py` beyond greps, and tests were not read. A claim of "no code" means a grep found nothing.
- The seven golden recipes, `data/story/personas.json` text (701 strings) and `templates.json` lines were not read line by line.
- Whether a map with few story places (a village-class map) gets a usable story, and whether the story works on non-US maps: no record found; not tested.
- git history was searched by subject and path, not exhaustively; an item marked "unclear" may have a commit under another name.
