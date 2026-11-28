# Service spots: where the stock game's services can go on a generated map

Date: 2026-11-25. Engine code only; the game was not run for any of this.

The owner's vision (STATUS, "later stages"): after a map is generated the tool scans it
for candidate spots for the stock services, and the user picks, moves, adds or removes
them in a wizard. This note covers the scanning half that now exists, what data backs
each service, what Lock Haven gives, and what the stock game needs to switch each
service on, as far as public modding documentation says.

Marking used below:

- **Measured**: computed here on the cached Lock Haven data.
- **Documented**: read in public modding documentation (URL given). Not tested in game.
- **Inference**: my own reasoning from the documentation. Not tested.

Nothing in section 4 was tested in game. No reverse-engineered engine source was used.

## 1. What was built

| Piece | Where |
|---|---|
| Fetch: OpenStreetMap points of interest (Overpass, `out tags center`) and Overture places (range reads of the release GeoParquet) | `engine/src/saearth/fetch/pois.py` |
| Mapping of real tags and categories to services, with scores and real/substitute | `data/services/stock-services.txt`, format in `data/services/README.md`, parser `generate/poi_rules.py` |
| Candidates: building, street, door position and heading, score with reasons, real or substitute, ranked | `generate/poi_candidates.py`, `generate/poi_doors.py` |
| Default selection: target per service, spacing, cross-service exclusion, hand choices applied | `generate/poi_selection.py` |
| Bridge that assembles the inputs from the cache (until map assembly moves into the engine) | `generate/poi_inputs.py` |
| Engine functions (CLI `saearth services ...`, JSON-RPC, MCP) | `api/services.py` |

Engine functions: `list_services`, `scan_service_spots` (offline unless
`allow_network`), `list_service_candidates`, `get_service_selection`,
`choose_service_spot` (pick or reject), `move_service_spot`, `add_service_spot`,
`clear_service_choice`. Choices are override-log entries in layer `service_spots`,
keyed by candidate ID (`<service>/<feature id>`), so they survive rescans; an entry
whose candidate is gone is reported as an orphan, never dropped. The scan writes the
candidate layer to `<map>/model/service_candidates.json`; no SA file is written.

Candidate IDs use the OpenStreetMap place when there is one, else the Overture place,
else the building, so turning Overture on or off does not orphan a choice on a place
that OpenStreetMap also has. This departs from the GERS-first order of
`model/ids.py` (owner question 1).

Services covered (in priority order): airport, hospital (respawn), police (respawn),
Pay 'n' Spray, mod garage, Ammu-Nation, car showroom, gym, Burger Shot, Cluckin' Bell,
Well Stacked Pizza, clothes shop (variant names the stock chain), barber, tattoo, bar or
club (variant bar, club, strip club), casino, 24/7, fuel station, driving school, boat
school, basketball court, safe house. Hospital and police use the same tag rule as the
parking stage (`amenity=hospital` without `emergency=no`), so respawns and emergency
vehicles agree.

## 2. Data per service

| Service | OpenStreetMap | Overture (taxonomy) | Substitutes |
|---|---|---|---|
| Airport | `aeroway=aerodrome/airstrip` | `airport`, `flight_school` | heliport |
| Hospital | `amenity=hospital`, `healthcare=hospital` | `hospital`, `emergency_department` | clinic, urgent care, doctors, fire station |
| Police | `amenity=police` | `police_station` | town hall, courthouse, fire station, government office, civic building |
| Pay 'n' Spray | `shop=car_repair` (body/paint flags), `craft=car_repair` | `auto_body_shop`, `automotive_repair` | car wash, tyres, fuel, industrial unit on a street |
| Mod garage | `service:vehicle:tuning`, `shop=car_parts` | `car_stereo_store`, `auto_parts_store`, `auto_detailing` | tyres, repair, industrial unit |
| Ammu-Nation | `shop=weapons/hunting` | `gun_and_ammo_store`, `hunting_and_fishing_supplies`, `shooting_range` | outdoor, sports, hardware, pawn, country store |
| Car showroom | `shop=car/motorcycle` | `auto_dealer`, `motorcycle_dealer` | car and truck rental |
| Gym | `leisure=fitness_centre` | `gym`, `boxing_gym` | sports centre, fitness or dance studio |
| Burger Shot | `amenity=fast_food` + `cuisine=burger` | `burger_restaurant` | any fast food, diner, grill |
| Cluckin' Bell | `cuisine=chicken` | `chicken_restaurant`, `chicken_wings_restaurant` | sandwich, taco, any fast food |
| Well Stacked Pizza | `cuisine=pizza` | `pizza_restaurant`, `italian_restaurant` | any fast food or restaurant |
| Clothes | `shop=clothes/boutique/shoes/second_hand/department_store` | clothing, boutique, shoe, department store | discount, variety, gift, jewellery |
| Barber | `shop=hairdresser` | `barber`, `hair_salon` | beauty, nail salon |
| Tattoo | `shop=tattoo/piercing` | `tattoo`, `tattoo_and_piercing` | vape, tobacco, beauty |
| Bar or club | `amenity=bar/pub/nightclub/biergarten/stripclub` | `bar`, `pub`, `dance_club`, `music_venue` | bar and grill, bowling, arcade |
| Casino | `amenity=casino/gambling` | `casino` | gaming centre, bingo hall (gambling places only) |
| 24/7 | `shop=convenience/kiosk` | `convenience_store` | supermarket, grocery, variety, liquor, pharmacy, fuel |
| Fuel | `amenity=fuel` | `gas_station`, `truck_stop` | none |
| Driving school | `amenity=driving_school` | `driving_school` | motor vehicle office, car rental, school building |
| Boat school | `leisure=marina/slipway` | `marina`, `boat_rental_and_training` | fishing charter, boat dealer |
| Basketball | `leisure=pitch` + `sport=basketball` | `basketball_court` | none |
| Safe house | `tourism=motel/hotel/guest_house` | `motel`, `hotel`, `bed_and_breakfast` | houses, terraces (real); apartments, garages (substitute) |

## 3. Lock Haven coverage (measured)

Snapshot: Overpass data of 2026-11-25T12:10:32Z; Overture release 2026-11-18.0.

- **OpenStreetMap**: 151 tagged points of interest in the padded box, 150 in the core,
  113 of them match a service rule. One Overpass request, 33 s.
- **Overture places**: 954 places in the padded box (17 permanently closed, left out),
  924 in the core, 322 match a service rule. One file of 16 and one row group of 512
  were read: 5.2 MB in 5 requests (STAC documents included), 3 s. Datasets on the records: Overture 954
  (every record), Overture-signals 668, meta 601, BrightQuery 173, Microsoft 124,
  Foursquare 41, AllThePlaces 14, Uberall 7, DAC 4, PinMeTo 1. The attribution line
  depends on which datasets the picked places come from (`data-sources-for-production.md`,
  section 10).
- Overture adds real coverage, so it is in by default (`overture_places=true`).
  OpenStreetMap only: Ammu-Nation, barber and casino have no real match, hospital and
  police one each, Pay 'n' Spray 3 real. With Overture: Ammu-Nation 1 real, barber 15,
  Pay 'n' Spray 26, hospital 4, police 2. Overture also brings wrong categories (a
  vehicle ignition-interlock firm listed as a clothing store, a fire hall listed as a
  bar). Places found only in Overture lose up to 0.25 of score by confidence.
- Scan of the whole core (cache to candidate layer): 14 s; 5585 buildings, 1074 places;
  698 candidates (648 with a door, 664 in a building); the layer file is 550 kB.
  Two runs gave a byte-identical file.

Candidates (after the cap of 250 per service) and default picks, with Overture:

| Service | Real cand. | Subst. cand. | From OSM / Overture / both / buildings | Target | Picks real + subst. |
|---|---|---|---|---|---|
| airport | 1 | 0 | 0 / 0 / 1 / 0 | 1 | 1 + 0 |
| hospital | 4 | 14 | 9 / 6 / 3 / 0 | 3 | 2 + 1 |
| police | 2 | 33 | 1 / 16 / 9 / 9 | 3 | 1 + 2 |
| pay_n_spray | 26 | 18 | 9 / 22 / 3 / 10 | 5 | 5 + 0 |
| mod_garage | 10 | 25 | 2 / 19 / 4 / 10 | 3 | 3 + 0 |
| ammu_nation | 1 | 12 | 2 / 9 / 2 / 0 | 4 | 1 + 2 |
| car_dealer | 8 | 3 | 1 / 6 / 4 / 0 | 2 | 2 + 0 |
| gym | 5 | 18 | 5 / 16 / 2 / 0 | 2 | 2 + 0 |
| burger_shot | 5 | 33 | 13 / 14 / 11 / 0 | 5 | 4 + 1 |
| cluckin_bell | 1 | 32 | 14 / 9 / 10 / 0 | 5 | 1 + 4 |
| well_stacked_pizza | 13 | 33 | 4 / 22 / 20 / 0 | 4 | 4 + 0 |
| clothes_shop | 16 | 13 | 1 / 20 / 8 / 0 | 6 | 6 + 0 |
| barber | 15 | 12 | 1 / 24 / 2 / 0 | 3 | 3 + 0 |
| tattoo | 8 | 17 | 3 / 18 / 4 / 0 | 2 | 1 + 1 |
| bar_club | 12 | 8 | 2 / 15 / 3 / 0 | 4 | 4 + 0 |
| casino | 0 | 1 | 0 / 1 / 0 / 0 | 1 | 0 + 1 |
| twenty_four_seven | 7 | 18 | 6 / 6 / 13 / 0 | 6 | 4 + 2 |
| fuel_station | 8 | 0 | 4 / 3 / 1 / 0 | 8 | 6 + 0 |
| driving_school | 0 | 6 | 0 / 2 / 0 / 4 | 1 | 0 + 1 |
| boat_school | 1 | 1 | 1 / 1 / 0 / 0 | 1 | 1 + 0 |
| basketball_court | 5 | 0 | 5 / 0 / 0 / 0 | 3 | 3 + 0 |
| safe_house | 250 (4348 before the cap) | 0 | 0 / 2 / 3 / 4343 | 12 | 12 + 0 |

No service is without a candidate. Substitutes only: casino (a bingo hall), driving
school (a title-and-tags office). Default picks: 81, of which 56 need a door (about 112
enex markers if each door is an entrance plus an exit: estimate) and 8 are drive-in
garages. Targets scale with the map: Lock Haven has 155 buildings per km2 against the
reference 300, so it gets about half the stock count of each service.

## 4. How each stock service is switched on (documented, untested)

Update 2026-11-25: much of this section was tested in game in
`docs/spikes/20-shop-doors.md` (doors, shop scripts, Pay 'n' Spray, restart points,
blips); where the two differ, the spike is right.

Main source: ZAZ, "The extern scripts and what they contain",
https://gtaforums.com/topic/979997-sadoc-the-extern-scripts-and-what-they-contain/ ;
the ENEX, GRGE, Garage, Interior, Streamed Script, SA SCM and Script.img pages of
https://gtamods.com/wiki/ ; OrionSR's enex documentation,
https://gtaforums.com/topic/331835-san-andreas-enex-documentation/ ; the Sanny Builder
opcode library (library.sannybuilder.com); the shopping.dat page
https://gta.wiki/w/Shopping.dat .

### General mechanisms (documented)

- **Enex** (IPL `enex` lines): entrance position and angle, marker size, exit position
  and angle, target interior, flags, a name, sky, peds, hours. The name pairs an
  entrance with its counterpart and is what scripts test. 376 of 400 slots are used by
  the stock game. Flags and links are kept in the save, so changes to existing markers
  need a new game. Flag 4 creates the linked pair at the start of a new game; 16384
  enables access. Script control: 07FB, 098E, 08E7, 094B and others.
- **Where interiors live**: entrance markers are in the city IPLs (LAn, SFs, countryN,
  ...), which our map removes. The interior side is in int_LA, int_SF, int_veg,
  int_cont, gen_int1..5, gen_intb, stadint and savehous. One interior shell serves many
  entrances (every Burger Shot leads to the single FDBURG interior). Inference, not
  checked: keeping those IPLs keeps the interiors, and a new map then only needs
  exterior enex lines with the stock names and target interiors. Whether the interior
  geometry sits in the same IPLs as the markers is not confirmed.
- **Interior IDs** (gtamods Interior page), for example Ammu-Nation 1/4/6/7, Binco 15,
  ProLaps 3, Burger Shot 10, Cluckin' Bell 9, Pizza 5, barbers 2/3/12, tattoo 3/16/17,
  24/7 4/6/10/16/17/18, gyms 5/6/7, police 6/10/3.
- **Garages** (IPL `grge`): position, door line, cube, flags, type, name. A door opens
  only if its model has IDE flag 2048 and is listed in object.dat. 50 garages, all used
  by the stock game (they sit in the exterior IPLs, so a replaced map frees them:
  inference). Types: 5 Pay 'n' Spray, 36 Loco Low Co, 37 Wheel Arch Angels, 38
  TransFender, 16-42 save garages (do not duplicate a save garage type: saved cars can
  be lost), 33-35 impound.
- **Streamed scripts** (`script.img`): declared in the main.scm source and compiled
  together with it; started with 0913 (from the main thread or the interior manager),
  attached to objects with 0929, to attractor peds with 0884, to code peds with 07D3,
  to random peds with 0928. Saving while one runs disables it after load.
- **The interior manager**: a main.scm thread (INTMAN) reads the name of the interior
  the player entered and starts the matching shop script, which loads the shopping.dat
  section of the same name (075E LOAD_SHOP) and runs the menu. A story-free main.scm
  therefore needs INTMAN or an equivalent for any shop. ZAZ published a stripped
  main.scm with only the Ammu-Nation script and the INTMAN starter, which suggests a
  small main.scm is enough at least for Ammu-Nation.

### Per service (documented unless marked)

| Service | Mechanism | Needs in our main.scm |
|---|---|---|
| Pay 'n' Spray | Garage type 5 with a door model. A forum test turned an unused stock garage into a working spray by editing its GRGE line alone (with the stock main.scm running) | Possibly nothing; resprays can be switched by 0299/02B9, 0335, 093A, 0A14 |
| Mod garages | Garage types 36/37/38 filter the vehicles; the tuning menu is streamed script CARMOD1, started from the main thread; prices in shopping.dat carmod1..3 | The 0913 start of CARMOD1 |
| Fast food | Enex FDBURG / FDCHICK / FDPIZA; INTMAN starts JUNKFUD (menu) and FOODBRAINS (staff); customers from 0884 attractor brains | INTMAN, the 0884 lines |
| Bars and clubs | Enex BAR1/BAR2; INTMAN starts BAR_AMBIENCE, which starts DANCE. Pool and arcade objects only set a variable; the games themselves are mission scripts run from a dispatcher in the main thread | INTMAN; the dispatcher and mission scripts for pool and arcade |
| Ammu-Nation | Enex AMMUN1..5; INTMAN starts AMMU; prices in shopping.dat ammun1..5. The shooting range is not documented (inference: a mission script) | INTMAN |
| Clothes | Enex CSCHP (Binco), LACS1 (SubUrban), CSSPRT (ProLaps), CSDESGN (Victim), CLOTHGP (ZIP), CSEXL (Didier Sachs); INTMAN starts CLOTHES | INTMAN |
| Barber, tattoo | Enex BARBERS/BARBER2/3, TATTOO/TATTO2/3; INTMAN starts BARBER or TATTOO | INTMAN |
| Gym | Enex GYM1..3, switched by the stock script (07FB); equipment through 0929 object scripts. The fighting-style trainer is not documented | 07FB on, the 0929 lines |
| 24/7 | Enex X7_11*; no shop script or shopping.dat section documented (inference: an enterable room only) | Enex only |
| Safe houses | Interiors SV* in savehous.ipl; saving (03D8), for-sale and owned property pickups (0518, 0517, 0542, 082F); prices in shopping.dat Property; save garages are GRGE types | All script-driven: pickups, save marker, purchase |
| Hospital, police respawn | 016C / 016D restart points; at most 8 hospital points per gtamods (more can crash); police limit not checked | Already written by `scm/minimal.py` (placeholder at the player start) |
| Fuel | Nothing functional documented | Scenery only |
| Car showroom, export | Not documented (inference: property purchase and mission code) | Unknown |
| Airport, flight school | Streamed script PLANES (check-in and flights); interiors AIRPORT/AIRPOR2 (14); flight school not documented | Unknown beyond PLANES |
| Driving, boat, bike school | Enex DRIVES/DRIVES2, BIKESCH; the tests are not documented (inference: mission scripts) | Unknown |
| Casino | Enex MAFCAS, TRICAS, CASINO2; INTMAN starts CASINO_AMBIENCE; slots, roulette, video poker, blackjack, wheel through 0929 objects | INTMAN, the 0929 lines |
| Basketball | Object script BASKETB through 0929 on the hoop models; challenge script BBCHAL | The 0929 line |
| Vending machines | Object scripts through 0929 on the machine models | The 0929 line |
| Impound | Garage types 33-35 plus streamed script IMPOUND | 0913 start |

## 5. Hard parts when candidates become working shops (inference)

1. **The script side is the gate.** Almost every shop needs INTMAN and the streamed
   scripts, compiled together with main.scm into a matching `script.img`. Our main.scm
   is written by the engine (`scm/minimal.py`), not compiled from the stock source.
   Either the engine learns to write the streamed-script table and the INTMAN logic, or
   it reuses the user's stock `script.img` with a main.scm whose header matches it, or
   the plugin starts the stock scripts. This is spike 3 and HANDOFF open question 3.
2. **Names are the contract.** A new entrance must carry the stock enex name (AMMUN1,
   FDBURG, ...) so INTMAN and shopping.dat find it, and the right target interior.
   Several stock names share one interior, so variants map to a fixed menu of shells.
3. **Interiors are elsewhere in the world.** Interior shells sit at fixed positions in
   the stock interior IPLs; keeping them while removing the stock exterior, inside our
   slim gta3.img and IDE budget (STATUS: the object store is already full), is untested.
4. **Limits.** 400 enex slots (stock uses 376: our map would replace the exterior half);
   50 garages; 16 distinct save-garage types; at most 8 hospital restarts; 82 streamed
   scripts. Lock Haven's default picks need about 112 enex markers and 8 garages
   (estimate).
5. **Drive-in garages need a door model** with IDE flag 2048 and an object.dat entry,
   placed in the generated building's facade, plus room inside the footprint for the
   car and a garage cube. Generated buildings are solid extrusions today.
6. **Doors on generated facades.** The candidate door is on the street side of the
   footprint (the same side the facade stage draws the shopfront), but the facade does
   not yet put a door mesh at that exact spot; the wizard's move edits and the facade
   door must agree.
7. **Saving.** Streamed scripts running at save time are disabled after load
   (documented); safe-house saving must avoid that.
8. **Minigames** (pool, arcade, betting, lowrider contest, schools) are mission scripts
   behind a dispatcher in the main thread: a bigger job than shops.

## 6. Known gaps of the scan

- Building-only candidates (safe houses in houses, industrial substitutes) name a
  footprint from the bridge's own rebuild of the buildings. The spike build also keeps
  footprints off the airfield and the railway and drops buildings deleted by hand
  edits; the bridge does not, so such a candidate can name a footprint the build later
  drops. Place candidates are keyed on the place and are not affected.
- Overture's categories are sometimes wrong; nothing checks a category against the
  building class.
- The `stock` counts that scale targets are my estimates, not counted from the game.
- The door heading convention follows `writers/ipl.py` and the spike scripts (0 north,
  counter-clockwise), which the ipl writer itself says is not yet confirmed in game.
