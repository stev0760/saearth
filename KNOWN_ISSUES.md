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

- **The sea is missing on coast maps** (0.7.9 and earlier). Where the map has sea or a
  tidal estuary, it is drawn as flat land at about the height of the shore, and bridges
  over it cross grass. Rivers and lakes are drawn. The next version adds the sea; a map
  made before needs its map data downloaded again for it. Still missing then: beaches
  where a swimmer could be trapped at the sea's shore, and piers and buildings standing
  in the sea.
- **The game can freeze for good near some fuel stations** (0.7.9 and earlier; fixed
  for the next version). The picture stops and the game stops answering, with no crash
  message. It happens on a map whose stock fuel-station canopy is also used elsewhere on
  the map. Until the next version: avoid that fuel station. With the next version, build
  the map again.
- **A "Respect - Lost" help box shows at the start of every new game** on a map with
  gangs switched on. It can cover the first opening box.
- **Missions are easy.** Defend missions end after few waves and race time limits are
  generous. Difficulty rises along a contact's chain but has not been tuned by play.
- **"Mission failed" does not show when you die or are arrested** during a mission. The
  stock game behaves the same way.
- **Saves do not carry over a rebuild.** A map built again starts from a new game; the
  older saves stay on disk and cannot be loaded.
- **The pause map's legend uses the stock game's words** for the icons the tool reuses
  for missions and contacts.
- **The casino is not in yet.** The betting shop is. A map made before version 0.7 needs
  its services scanned again to get a betting shop.
- **Drinks machines, arcade cabinets and food stands do nothing or are missing.** That
  leaves a 24/7 with nothing to do inside, as the stock game has no counter to buy at.
- **Attackers in a defend mission can start far away** when the place is far from a
  road.

## Shops and safe houses

- **A picked shop that cannot get an entrance is not replaced.** If there is no room in
  front of its door, or the entrance would end up inside a building, that shop gets no
  entrance and no icon, and no other shop of the same kind takes its place. Narrow
  old-town streets lose the most shops this way.
- **Storefronts without an entrance look like you could walk in.** Only the shops the
  tool picked get an entrance; the rest get a front and a sign. The radar icon marks
  the ones you can enter.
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
- **A hospital or police respawn point can end up badly placed** on a building with an
  awkward outline.

## The world

- **Big, dense cities are experimental.** Interchanges and stacked roads come out
  broken, steep streets are rough, street furniture is thinned hard, and a build takes
  hours. Towns and small cities are what the tool does well today.
- **Some trees are not solid.** Trees added from satellite land cover have no collision
  away from roads.
- **Road tunnels, narrow old-town streets and quays are weak.**
- **Some fuel stations get no sign, or nothing at all,** when the lot has no room or a
  building stands between the station and the street.
- **Power lines:** transmission towers appear at about 300 m, substations are sparse,
  and a street wire can pass through a single tree.
- **Street lamps on highway bridges can stand at half height.**
- **Landmarks are plain.** Stadiums are solid blocks, shopping centers are ordinary
  buildings, and tall buildings share one look.
- **A business can get the wrong kind of shop** when the open map data labels it
  wrongly. You can change or reject it in the app.
- **Names in scripts the game's fonts cannot draw are written in Latin letters.**

## The app and builds

- **A full build of a town takes 15 to 20 minutes.** Changes to the story, missions,
  gangs, money, weather, pins or the starter house rebuild in under a minute; a change
  to a building, a safe house pick or a garage is a full build.
- **Closing the app or putting the computer to sleep stops a running build.**
- **The first download of a map waits on a public map server** and can take a few
  minutes.
- **A change made by an AI assistant does not show in an open panel** until you select
  the map again.
- **A map found in your game copy cannot be brought into the library** unless you
  point the app at the folder it was made in (Setup, "Where your maps are kept").
- **Windows only, and only the original PC version 1.0 US of the game.**
- **The app is not signed.** Windows asks before it runs it the first time.
