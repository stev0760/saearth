SAndbox Earth {version}
======================

Turns a real place, up to 6 x 6 km, into a sandbox map for the original San Andreas
on PC, built on your own computer from your own copy of the game.

This is an early alpha. Things will be rough. KNOWN_ISSUES.md lists what is known to
be wrong and how to report something new (https://github.com/stev0760/saearth/issues).
CHANGELOG.md says what is in this version.


What you need
-------------

- Windows 10 or 11, 64-bit.
- Your own copy of the game for PC, version 1.0 US. Setup tells you which version it
  found. Other versions and the remastered edition do not work.
- About 6 GB of free disk space for the separate copy of the game the tool works in,
  and 1 to 3 GB more for each map.
- An internet connection. Map data is downloaded when you make a map.
- Microsoft Edge WebView2 Runtime. Windows 11 has it, and so do most Windows 10
  computers. If the app does not open, get the "Evergreen Bootstrapper" from
  https://developer.microsoft.com/microsoft-edge/webview2/ and try again.


How to start
------------

1. Unzip the whole folder to a place you can write to, such as your Documents folder.
   Do not start the app from inside the zip, and do not put it in Program Files.
2. Double-click "SAndbox Earth.exe".
   Windows may say "Windows protected your PC", because the app is not signed.
   Click "More info", then "Run anyway".
3. Open Setup and work down the list: choose your game folder, make the game copy,
   get the add-ons. Your original game is only read. It is never changed.
4. In the Library, make a new map: pick a place, download its data, build, install,
   play.


Good to know
------------

- Building a small town takes a few minutes on a fast PC with many processor cores,
  and longer on a smaller one. A big city takes several times as long and is
  experimental.
- A map starts with a new game. Saves belong to one build of a map: after you build a
  map again, its older saves are kept on disk but cannot be loaded.
- Missions, gangs, side jobs and money are switched on per map, in the map's story and
  money panels, before you build.
- You can let an AI assistant work on your maps. The "Assistant (MCP)" screen in the app
  says how.
- Your maps are kept in %LOCALAPPDATA%\saearth unless you choose another folder in Setup
  ("Where your maps are kept": pick a drive with room, or the folder of maps you made
  before). Your settings are in %APPDATA%\saearth. The game copy is the folder you chose
  in Setup. Deleting this application folder removes none of them.
- Maps that are installed in your game copy but not kept in your library show at the
  top of the Library as "Found in your game copy", with a Play button.
- To remove everything: delete this folder, the game copy folder, and the two folders
  named above.


Legal
-----

SAndbox Earth is free software under the MIT license (LICENSE.txt). NOTICE.md and
THIRD-PARTY-LICENSES.txt list what else is in this folder and where map data comes
from.

No game files are included. This is an unofficial fan project. It is not affiliated
with or endorsed by Rockstar Games or Take-Two Interactive. Maps you build contain
material from your own game and are for your own use: share recipes, not built maps.
