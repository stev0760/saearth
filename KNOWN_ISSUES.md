# Known issues

SAndbox Earth is an early alpha. This page lists what is known to be wrong or missing,
so you can tell a known rough edge from a new bug. What each version changed is in
`CHANGELOG.md`.

## Found something that is not on this page?

Open an issue: https://github.com/stev0760/saearth/issues

It helps a lot to include:

- the version (top right corner of the app);
- the place the map is of, if you are comfortable sharing it, or at least the kind of
  place (small town, old city center, desert, coast);
- what you did, what you expected, and what happened;
- for a crash or anything odd in the game: `saearth-runtime.log` from your game copy
  folder (the one you chose in Setup), and for a crash also `modloader\modloader.log`
  from the same folder;
- for something that looks wrong in the world: press **F8** in the game while looking
  at it. That writes a line to `saearth-reports.txt` and a picture into
  `saearth-reports` in the game copy folder. Attach both.

Please do not attach game files or a built map. They contain material from the game.

## In the game

- **A boat race course can pass too close to a bridge pier.** On one test map the
  course runs 0.3 m from a pier standing in the river. A boat that hits it at race speed
  rolls, catches fire and explodes a few seconds later, which kills the player. Steer
  wide of bridge piers.
- **A long story can come out one mission short.** A haircut errand is left out of the
  build on some maps when the barber the story picked is replaced by another.
- **The dirt race clock can be too tight on a long course.** On one test map it ran out
  about 17 seconds early at a steady pace.
- **A new contact may not be announced.** The help box that says a contact has work
  for you was never seen to appear in testing; the contact's radar icon still shows.
- **A river on steep ground can have one short dry break** where it is very narrow.
- **A "Respect - Lost" help box can show at the start of a new game,** with or without
  gangs switched on. It goes away by itself after a few seconds and can cover the
  first opening box.
- **Missions are easy.** Defend missions end after few waves and race time limits are
  generous. Difficulty rises along a contact's chain but has not been tuned by play.
- **"Mission failed" does not show when you die or are arrested** during a mission. The
  stock game behaves the same way.
- **Most rebuilds start a new game.** Your saved games load again after a rebuild only
  when the build changes no script and no placed thing. Changing only your teleport
  pins, reviewing findings or changing the weather mix keeps them. A build that changes
  only how things look (models, collision, textures) may keep them; the build result
  says whether it did. Any other change, including a script change, starts a new save
  folder. The older saves stay on disk and load again if you go back to that build. The
  build panel shows the outcome. [Progress transfer](docs/story-continuity.md)
  is experimental. It sets New Game defaults and requires a rebuild. An older
  save without an index can provide cash only.
- **The pause map's legend uses the stock game's words** for the icons the tool reuses
  for missions and contacts.
- **The casino is not in yet.** The betting shop is. A map made before version 0.7 needs
  its services scanned again to get a betting shop.
- **Drinks machines, arcade cabinets and food stands do nothing or are missing.** That
  leaves a 24/7 with nothing to do inside, as the stock game has no counter to buy at.
- **Attackers in a defend mission can start far away** when the place is far from a
  road.

## Shops and safe houses

- **Storefronts without an entrance look like you could walk in.** Only the shops the
  tool picked get an entrance; the rest get a front and a sign with their own name. The
  radar icon marks the ones you can enter.
- **A shop with no name in the map data shows a plain word,** such as "Clothes".
- **On a hillside a shop's sign can end up on the roof,** far above its street door,
  when the wall over the door has no room for it.
- **A shed can be drawn as a garage with a shut door and a driveway** beside a building
  that was picked as a safe house but has no door you can reach. Rare.
- **Built garages look plain:** tinted concrete with a flat roof, not the house's own
  walls and roof.
- **A Pay 'n' Spray can be a simple bay instead of the stock garage building.** Where
  the stock spray garage does not fit beside a business, the tool builds a plain bay
  with the game's spray garage door and Pay 'n' Spray sign.
- **Garage doors on built garages are new and little tested.** If the door of a safe
  house garage or a Pay 'n' Spray bay does not open or close for you, please report
  it.
- **Most safe house rooms were matched to city, town or country without being seen in
  the game.** A room may not suit its place.

## The world

- **Big, dense cities are experimental.** Interchanges and stacked roads come out
  broken, steep streets are rough, street furniture is thinned hard, and a build takes
  several times as long as a town's (10 to 15 minutes on the developer's 24-core PC,
  longer on a smaller one). Towns and small cities are what the tool does well today.
- **Crowded junctions in dense cities can come out mangled.** Where several roads, a
  bridge, footpaths and a plaza meet in a small space, the tool can draw traffic lights
  where no traffic passes, sidewalks that wind around each other, and guardrails that
  zigzag along the edges. A big, dense map has many of these. It is not known yet
  whether the tool can get them right.
- **The ground rises towards big buildings.** The elevation data includes the roofs of
  large buildings, so the ground under and just around a supercenter or a warehouse is
  a few metres higher than the parking lot. Stores stand at the lot's level with their
  doors on the ground in front of them, and a graded car park now runs level up to the
  wall of a building of 1,500 square meters or more standing within 6 m of it; elsewhere (the sides and back of the building, a walk
  wider than 6 m in front) the ground can still rise to the walls.
- **Car parks on a steep hill stay as they were.** A car park too steep for one even
  surface is split into terraces with banks between them; one too steep even for that
  is left on the raw hillside, with no parked cars. A street running higher than a car
  park beside it meets the lot with its bank or, where that would be too high, its
  retaining wall (about 3 m on the Lock Haven campus lot of the owner's play test).
  Where an aisle comes in from a street at another height there can be a kink at the
  entrance, and the build reports more rough service roads than before. Not yet seen in
  game.
- **Some trees may still not be solid.** Trees added from satellite land cover used to
  have no collision away from roads. The code now gives them collision everywhere, but
  that has not been checked by driving into them in game, and the effect on frame rate
  has not been measured yet.
- **Narrow streams have no water.** A stream under about 13 m wide is a dry stony bed
  in the ground, and so is a wider one that the game's water limits leave out. Where a
  dry bed meets a stream with water, or a stream meets a broad river, the join can look
  rough.
- **Road tunnels, narrow old-town streets and quays are weak.** Where streets are
  dense and winding, a building can reach into a street. It shows most in dense towns
  and cities: streets used by traffic are drawn wider than the real ones, because the
  game's two lanes need the room, and the extra width can run into a wall.
- **Traffic cuts corners and can stop at them.** At a junction of narrow streets a car
  can turn across the corner, run into the street-name sign post or the curb and stand
  there, usually for under half a minute, sometimes with a short queue behind it. The
  corners have no rounding, and traffic's path starts its turn a few meters short of
  the junction where a crosswalk is mapped.
- **Traffic struggles in narrow streets.** Where a building reaches into a street, cars
  can stand half inside its wall and hold up the cars behind. The streets are already
  about as narrow as the game's traffic can use, so they will not be made narrower.
- **Where a wide sidewalk meets a narrow one at a corner,** the wide slab can end at an
  angle and leave a small patch of grass in the corner.
- **Some bridge edges have no parapet,** where two bridge decks run close side by side
  or overlap at slightly different heights.
- **Driving on the left is new.** The runtime plugin keeps the game's traffic on the
  left, so a left-hand map needs the plugin of this version: let Setup update it. Not
  tried yet on the left: police road blocks and a long drive by a person. Another
  traffic mod that draws far-away car lights by its own rule (Project2DFX) would
  show them on the right.
- **Regional looks are new and few.** Central Europe, the British Isles, the Nordic
  countries, the former Soviet countries, Mediterranean Europe, southern Africa, East
  Africa and the US West Coast have their own building styles, and dry places get a desert town; other places look
  like the north-eastern US. The Mediterranean look has no balconies or domes yet, and
  a white island town looks like the mainland. Cars, people and street furniture are the game's own American mix everywhere;
  road signs are a plain European set in those European regions and American
  elsewhere. A map made before 0.8 gets its country downloaded by its next build,
  which needs a connection for that (or choose its locale and driving side by hand).
- **Rainforest, humid subtropical and tundra places get the temperate look:** the ground
  and plants of the north-eastern US. There is no snow. (Tropical places with a dry
  season have the savanna look.)
- **The app marks the desert, boreal, Mediterranean and savanna biomes "not tested in
  game yet".** Each has been seen in game.
- **Flat cloud sheets can lie on high ground,** as on Mount Chiliad in the original
  game. Towns and most roads stay clear.
- **Norway and Finland have white center lines** like the rest of the Nordic countries,
  though theirs are yellow.
- **An area whose names are in another script and whose map data was downloaded before
  this version keeps its unnamed districts,** even in a new map of the same area. The
  place names are made once, when the area's data is first downloaded, and the tool
  does not make them again yet. Districts with no English name in OpenStreetMap stay
  unnamed on any map.
- **Zone names lose letters such as ø, æ and ß:** "Tromsø" shows as "Troms".
- **Houses with an L-shaped outline get a flat roof.** In a town of ranch houses that
  can be half of them.
- **In a British or Irish terrace, houses of different depth step their ridges,** and
  a row of small houses whose outlines do not quite touch keeps a gable for each house.
- **Some fuel stations get no sign, or nothing at all,** when the lot has no room or a
  building stands between the station and the street.
- **Power lines:** transmission towers appear at about 300 m, substations are sparse,
  and a street wire can pass through a single tree.
- **Landmarks are plain.** Stadiums are solid blocks, shopping centers are ordinary
  buildings, and tall buildings share one look.
- **A business can get the wrong kind of shop** when the open map data labels it
  wrongly. You can change or reject it in the app.
- **Names in scripts the game's fonts cannot draw are written in Latin letters.**

## The app and builds

- **How long a build takes depends on your computer.** On the developer's 24-core PC
  a full build of a town takes 2 to 4 minutes and a big, dense city 10 to 15; a PC
  with fewer cores is slower, and no figure is promised for it. The app shows an
  estimate from your own last build. Changes to the story, missions, gangs, money,
  weather, pins or the starter house rebuild in under a minute. A change to a
  building's look or height, a name board, a shop or garage choice, a prop or a kit
  item keeps the first part of the last build and is somewhat faster than a full
  build. A change to a road, a junction, a railway or a flood bank, and removing a
  building, is a full build.
- **Closing the app or putting the computer to sleep stops a running build.**
- **The first download of a map waits on a public map server** and can take a few
  minutes.
- **A change made by an AI assistant does not show in an open panel** until you select
  the map again.
- **A map found in your game copy cannot be brought into the library** unless you
  point the app at the folder it was made in (Setup, "Where your maps are kept").
- **Windows only, and only the original PC version 1.0 US of the game.**
- **The app is not signed.** Windows asks before it runs it the first time.
