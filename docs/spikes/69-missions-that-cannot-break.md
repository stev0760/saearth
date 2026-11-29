# Spike 69: generated missions that cannot break

Status: finished (see the end: what is left).

Date: 2026-11-29. Lane: `scm/`, `generate/story*.py`, `api/story*.py`, the plugin's
test commands and its gang-war guard. Words: **seen** = in the game, through
`tools/spikes/run_unattended.py` (muted, unattended); **read** = gta-reversed or the exe
bytes as documentation; **inferred** = my reasoning, not checked.

## 1. Mission points never inside buildings

**What broke (offline, the dense city map's own story):** the first delivery's drop at
(-295.2, 764.5) lies inside the 9,022 m2 stadium footprint. The stadium's story place
has a door at (-293.1, 763.2) facing 59 degrees; the marker 2.5 m out from it is still
inside the block. The same story had more: the second contact's start and the contact
beside it inside a building (three missions), and the first contact standing inside
a wall (four missions). Checked by running the new check over the owner's story file
(read only; the owner's library was not changed).

**Rule (all maps, `generate/story_reach.py`):** the map's building footprints (outer
rings; a courtyard counts as inside) are kept in the model folder as
`story_blockers.json` by the story-place scan and by the generator (which reads them
from the cached map data when missing: 31 s once on the dense city map, then 1 to 3 s
per call). Every point a mission needs is moved out of buildings at the source:

- a story place's marker spot (start, pickup, drop) walks along the line towards the
  nearest street until it is 1.5 m clear of every wall; the way it faces is turned (0,
  180, 90, 270 degrees) until the contact standing 2 m beside it is clear too;
- objective points (collect, drop, defend; 3.5 m clear when a van is made there), the
  chase car (2 m) and a takeover's gang members get the same treatment;
- no clear point within reach: the template is skipped with the reason, so the chain is
  never broken by a mission left out. The same now holds for a point outside the
  playable map (a drug run on the dense city map had one; before, that mission was
  left out and the missions after it would have waited for it for ever); and when a
  generated mission is left out for any other reason, the ones waiting for it wait for
  what it waited for.

**The check:** `validate_mission` takes the footprints and names every point inside a
building: the start, the contact beside it, each objective's point, a vehicle's point,
each takeover gang member's point. `list_story` (with `buildings_checked`),
`list_missions`, `validate_mission`, `add_mission` and `edit_mission` use the map's
footprints, so hand-written missions are checked too. The build itself does not check
(it has no footprint file of its own; a hand mission inside a building still builds:
the app and the assistant see the problem first).

**Result (offline):** the dense city map's story made again: 60 points, none inside a
building (the stadium drop now at (-314.7, 772.3), outside the stadium on its street
side); all 10 missions compile. Lock Haven: 59 points, none inside, all 10 compile.
**Not seen in game**: no dense-city build was made (a full build of that map takes
about two hours).

## 2. Takeover missions and the gang war crash

### The crash, read

The fault address 0x004458C4 is inside `CGangWars::CreateDefendingGroup` (0x4453D0),
called at 0x446CA1 from the per-frame war update (return address 0x446CA6, which the
owner's stack shows). The exe bytes there (read from the user's own exe): a call to
`CPathFind::FindNthNodeClosestToCoors` at 0x4458AB, then at 0x4458C4
`movsx ecx, word [eax+edx+0Ah]`, the read of that node's position, with no check of
the answer. In gta-reversed (as documentation) this is the loop that puts three gang
cars on the three car nodes nearest the point of attack within 100 m.

That routine belongs to the **enemy attack on a zone the player's gang holds** (stock
help text "Our 'hood is under attack!"), not to the war a takeover starts. The game
starts such an attack by itself when wars are on and no mission runs: it picks a Grove
zone next to an enemy zone and puts the point of attack at the centre of that zone's
box at height 10, with the purple gang icon on it. The routine runs once the player is
within 70 m of that point. Height 10 is right for the stock city; our maps stand on the
real ground, and a box centre can also be far from any road. This fits the owner's
report: the purple icon far to the south, and the crash the moment he reached it.

The takeover mission's part in it (inferred from the code before this spike): the
mission put its enemies on road points 45 m round its point, which can be in another
zone box; the stock war only starts in the zone the player stands in, so the kills
went nowhere, the mission could neither pass nor fail, and its red markers stayed. A
takeover passed earlier had switched wars on for good, so after the mission ended the
stock attack came (the game shortens the time to the next attack to 30 s while a
mission runs).

### The crash, seen

Old build `local/spikes/m68a` (spike 68's Lock Haven build), new plugin.

- `gw_probe` (`local/shots/m69-gw-probe`): the three node answers at nine zone-box
  centres. In the valley (ground 36 to 55 m) all three come back at height 10 and on
  the ground. On the high ground (box centres at 179 m and 219 m) every answer at
  height 10 is "no node" (area 65535); on the ground at 179 m two of three come back,
  at 219 m none (no road within 100 m).
- `gw_crash_old` with the guard switched off (`local/shots/m69-gw-crash-old`): an
  attack set up on the box whose centre stands at 179 m (`gwforce`, the state the
  stock attack leaves), the player 50 m from the point: **FAULT code=C0000005
  addr=004458C4**, stack through 00446CA6 and 0053C127, as in the owner's crash.
- `gw_guard_on`, the same with the guard on (`local/shots/m69-gw-guard-on`): no fault.
  The guard put the point on the ground (179.2 m), found fewer than three nodes there,
  moved it onto the nearest car node (2602.2, -1718.8, 152.2), and the stock routine
  then made its group: the player, standing still, was shot dead about 9 s later.

### The guard (plugin, `plugin/src/gangwars.cpp`)

With a map active the call at 0x446CA1 is pointed at a guard (after checking the call
is the exe's own). Before the stock routine runs, the guard asks the path finder the
same three questions it will ask; only if all three come back as loaded nodes does
the stock routine run. Else the point goes on the ground, then onto the nearest car
node; if there are still not three nodes, the guard answers "not made yet" (as the
stock routine does when nodes are not loaded) and logs it once. Nothing else of the
war changes. This changes stock code; the owner should know (below).

### The takeover rule

- The generator picks the zone box, then the start of the fight and three or four gang
  members on street points where the map shows that box (the smallest box holding the
  point, as the game and the build's zone lookup pick it; not a smaller box nested in
  it). A box without three such points is not used. The members are kept in the
  document (`provokers_at`).
- The script puts a blip on the start of the fight and does nothing else until the
  player is inside the box; then it switches wars on, holds the war to that box, and
  makes the gang members there. If they are all down and no war started (killed from
  outside the box, say), another group comes 8 s later while the player is inside.
- The mission check refuses gang members outside the box of the start of the fight.

## 3. Red markers on dead enemies

Every ped the script marks (defend attackers, takeover gang members) is checked in
every wait of the mission: when it is dead its marker goes. The cleanup takes off
every marker the mission made (attackers, gang members, the protected ped, the chased
car), passed or failed; before, they were only taken off on success, so a failed or
abandoned mission left them on the radar. Templates checked: delivery and heat (coord
blips only, already removed), race and dealing (coord blips), chase (the car's blip,
now also removed in the cleanup), defend and takeover (above).

## 4. Icons by kind

Stock radar icons, no new art, the owner's table: delivery 51 (truck), dealing 52
(dollar), race 53 (checkered flag), chase 55 (car, the impound icon), heat 43 (red
swirl), defend 19 (red flag), takeover 59 (purple man, Ballas) or 60 (yellow, Vagos),
anything else 37 (question mark). Checked on the icons themselves (decoded from the
user's own `hud.txd`): `radar_Flag` (53) is the checkered flag and `radar_race` (33) is
a trophy, so 53 is the race icon.

The two caveats (read in gta-reversed `CRadar`, and the user's own `american.gxt`):

- **Legend text.** The pause map's legend names each icon with the stock word: 51
  "Trucking", 52 "Robbery", 53 "Race Tournament", 55 "Car impound", 43 "Triads", 19
  "Enemy Attack", 59 "Ballas", 60 "Los Santos Vagos", 37 "Mystery". The keys are
  LG_48, LG_51, LG_52, LG_57, LG_40, LG_16, LG_59, LG_60 and LG_63. Our text writer
  refuses to override a stock key on purpose; replacing these per map is the owner's
  call (left as stock).
- **Behavior.** None of these icons has behavior of its own in the radar code. They
  fall in three groups of the pause map's filters: truck, dollar, checkered flag and
  car with the "locations" icons; question mark, Triads swirl and the gang men with the
  "contacts"; the red flag with "other". The dollar icon is one of the few the radar
  also shows inside interiors (contact points are hidden on a mission and in
  interiors anyway). The purple man is also the stock game's own icon for a Ballas
  attack on a held zone.

## 5. The save's name

A passed mission runs the stock "last mission passed" command (0318) with its title's
text key, so the next save carries the mission's title (read: the save's name comes
from that key, gta-reversed `CSimpleVariablesSaveStructure::Construct`; "In the
beginning" only while it is empty).

## Builds and determinism

Story generator version 2: a story generated again for the same map comes out
different (moved points, takeover boxes and gang members). The compiled script changes
for unchanged mission documents (marker checks, icons, the save name). The build's own
generator version (9) was not changed.

## In game: build m69a (Lock Haven, the story as first generated)

Build `local/spikes/m69a` (`local/spikes/m69/build.sh m69a`: spike 68's flag set from
the private library copy, 1,386 s, exit 0). Other agents changed build files during it
(tree before/after in `local/spikes/m69/`), so this build is not a clean reference.

**The build left the takeover out:** "provokers_at 3: the point is not in the zone box".
The zones are made again at every build; the ones the story was generated with (the
owner's build of 2026-11-28) differed from this build's (Grove 2 boxes instead of 3,
other box edges). A gang member's street point had landed in the neighbouring box.
Fixed (54eb3a5): a gang member whose point is not in the box of the start of the fight
stands beside that start instead, with a note in the build log; the mission is never
left out for it. Nothing waited for that takeover, so the chain stayed whole here; on
another map it would not have.

Run `local/spikes/m69/story_a.shots.txt` (`local/shots/m69a-story`), seen:

- Icons: at the new-game start the one available mission showed sprite 43 (heat);
  after its passed flag was set, 51 (delivery) and 19 (defend); after the flag of the
  chase's predecessor, 53 (race) and 52 (dealing). All contact points (blip type 5).
- Defend: the six attackers stood on car nodes 138 to 162 m from the yard (the nearest
  car node to each point of the 45 m ring; the yard is far from roads), out of the
  test's kill radius, and shot the standing player dead at 70 s: the mission failed
  (current mission -1, not passed). After that failure no red marker was left anywhere
  on the map (no ped or car blip within 6 km): the cleanup took them off. The red
  markers have colour 7 ("threat", drawn red), not 0; the test command's `red` filter
  was fixed to take both.
- The save's name was not shown here (nothing was passed).

## In game: build m69b (Lock Haven, the story made again on the new zones)

The story was generated again in the private copy (the zones now from m69a's build;
the starter house had moved too, so the whole chain differs) and built as
`local/spikes/m69b`. A first try died in another agent's uncommitted street-furniture
change (an out-of-memory array in `generate/streetscape.py`); the build that counts was
made from a clean worktree of HEAD (`local/spikes/m69/build_wt.sh`, 1,413 s, exit 0):
10 missions compiled, both takeovers kept (zones SZ00171 and SZ00301).

Run `local/spikes/m69/story_b.shots.txt` (`local/shots/m69b-story`), seen, no fault:

- **Icons:** at the start 51 (delivery); after it 43 (heat) and 59 (takeover against
  Ballas, purple man); after the takeover 52 (dealing) and 55 (chase); after the chase
  53 (race) and 19 (defend). With m69a every kind in the owner's table has been seen
  except the yellow man (no Vagos takeover on this map) and the question mark (no
  hand-written mission).
- **Takeover 66:** after the start and 2 s later, a plain blip on the start of the
  fight 505 m away and nothing else: wars off, no training zone, no gang there
  (`gwstate t_started`, `peds t_nobody_yet`). Inside the box: wars on, the war held to
  SZ00171 (training zone 171, one specific zone, kills on a mission count), four Ballas
  (ped type 7) 28 to 35 m away at the generated street points, four red markers. The
  test killed them (damage from the player): their four markers went at once while
  the mission ran on (`blips t_after_kill`: none). The stock war started (state 1),
  its waves came (peds flagged as attack wave), the test killed them, the zone went to
  Ballas 11 / Grove 14 and the mission passed (passed flag 1, current mission -1).
- **Defend 70:** six attackers with red markers 60 to 66 m from the yard; all killed at
  once; their markers went at once, the hold ran on to its end, the mission passed.
- **Save name:** after the takeover `last_passed=SAE1U00` (its title key); after the
  defend `SAE1Y00`. That is what the save takes its name from (read); a save was not
  made and the load menu was not looked at.
- Not seen: a war with the takeover's gang killed outside the box (the regroup path);
  the guard on m69b (no enemy attack came in the run).

## What is left

- Item 1 is only checked offline (no dense-city build was made).
- The legend words stay stock until the owner decides.
- Defend attackers stand on the nearest car node to each point of a 45 m ring; at a
  yard far from roads that is 140 to 160 m out (m69a). Not changed here.
