# Making a release

The release is a Windows application for people who do not write code: a zip with a
folder to unpack and an exe to double-click. There is no installer.

## What is in the zip

    SAndbox-Earth-<version>-windows-x64/
      SAndbox Earth.exe            the app (Tauri); it starts the engine below
      engine/saearth.exe           the engine, frozen with PyInstaller
      engine/_internal/            the engine's Python runtime and libraries
      engine/saearth.asi           the runtime plugin the app puts into the game copy
      data/                        the tool's rules, presets and fonts
      README.txt                   how to start, for the player
      KNOWN_ISSUES.md, CHANGELOG.md, LICENSE.txt, NOTICE.md, THIRD-PARTY-LICENSES.txt

About 300 MB unpacked, 110 MB zipped. It contains no game files and nothing from
`local/`. The player's maps go to `%LOCALAPPDATA%\saearth`, the settings to
`%APPDATA%\saearth`, and the game copy to the folder chosen in Setup; none of them is
inside the application folder, so a new version is a new folder and the old one can be
deleted.

Why the engine has its own folder: the engine looks for `data` two levels above its own
package. That is the repository root in a source checkout (`engine/src/saearth`) and
the application folder in the zip (`engine/_internal/saearth`), so no path in the
engine differs between running from source and running packaged. The app looks for
`engine/saearth.exe` beside itself (`app/src-tauri/src/lib.rs`) and says so plainly
when it is missing, which is what happens when the exe is started from inside the zip.

## Build it on your own computer

`BUILDING.md` at the top of the repository is the step-by-step page, from what to
install to what to do when a step fails. In short:

    python tools/dev.py setup --app
    python tools/dev.py package

Needs the project environment, Node with pnpm, Rust 1.100 (it builds the app shell and
the engine's native texture encoder, `engine/native`), and for the plugin Visual Studio
with the C++ x86 tools and plugin-sdk checked out as `plugin/README.md` says. The result
is `dist/SAndbox-Earth-<version>-windows-x64/` and the same folder as a zip.
`--skip-engine`, `--skip-app` and `--skip-plugin` reuse a part built before.

The script (`tools/package.py`) does five things:

1. Builds `engine/native` (the compiled DXT texture encoder, `saearth_native`) and
   freezes the engine with PyInstaller, the module included, into one folder (not one file: a one-file exe
   unpacks itself on every start, and the app and assistants start the engine often).
2. Builds the app executable with `tauri build --no-bundle`.
3. Builds the runtime plugin.
4. Assembles the folder, with the licence texts of every Python package in the engine
   written out from the build environment (`THIRD-PARTY-LICENSES.txt`).
5. Runs a smoke test on the result with none of the project's settings: the engine
   starts, reports its version, reports `texture encoder: native` (the build fails if
   the module is missing: a release must not ship the slow Python fallback), and reads
   its rule tables from the packed `data`.

## Release through GitHub

`.github/workflows/release.yml` runs the same script on a Windows runner, with Rust 1.100.
The module's crates are listed in `THIRD-PARTY-LICENSES.txt` and `NOTICE.md`.

1. Set the version in one go: `engine/src/saearth/__init__.py` (`__version__`),
   `app/package.json`, `app/src-tauri/Cargo.toml`, `app/src-tauri/Cargo.lock` (the
   `sa-earth-app` entry) and `app/src-tauri/tauri.conf.json`. Add the `CHANGELOG.md`
   entry. Bump `GENERATOR_VERSION` when builds of existing maps come out different.
2. `python tools/dev.py check` and `python tools/dev.py app check` pass.
3. Commit, tag `v<version>`, push the branch and the tag.
4. The workflow checks that the tag matches the version, runs the checks, builds the
   zip and makes a draft release with the zip attached. Look at the draft, then publish
   it by hand.

Run from the Actions page without a tag, the workflow only builds, and the zip is kept
as a workflow artifact.

## What was proven, and what was not

Proven on the developer's computer on 2026-11-29, with the packaged files and none of
the project's settings in the environment:

- The frozen engine starts, reads every rule table, and answers a real MCP client
  (97 tools).
- The app starts, starts its engine, shows the first-run Setup screen and finds the
  game folder; closing the app stops the engine.
- A full build of the Lock Haven test map by the frozen engine, missions, gangs and side
  jobs switched on (they are copied from the game's own script at build time): it
  finished in 1,092 seconds, the same as the engine run from source (1,084 to 1,095),
  with 3,205 files. Its output was not compared byte for byte with a source build.
- The same build again with the engine out of the final 0.7.0 zip, power lines and the
  new fuel stations in: 979 seconds, 3,214 files, no error; its log shows the same
  counts as the build from source (908 wire spans, 6 of 7 fuel stations, 23 pumps).
- `BUILDING.md` followed to the letter in a fresh clone with a clean environment:
  setup 69 seconds, `package` 5 minutes 22 seconds, and the zip passed its smoke test.

Proven since, on 2026-11-30: the GitHub workflow builds the release (v0.7.6 and
v0.7.7, about 10 minutes each, plugin included). The v0.7.7 zip it attached was
downloaded and started on the developer's computer with a test library and settings:
the app starts its engine, shows the library and the map, and stops the engine when
closed; its map tiles go out with the app's own User-Agent. The workflow has built
every tag since, to v0.8.7. v0.9.0 was the first with the Rust step: its tag run
failed on a mistake in the workflow file, so its zip was built by the same workflow
started by hand on `main` two commits later (only the workflow files differ) and
attached by hand; it was published as a pre-release on 2026-12-15 and withdrawn that
day (a build from its app never finished on Windows; v0.9.1 replaces it). Each draft is published by hand, on the owner's word:
v0.8.1 and v0.8.2 were published as pre-releases on 2026-12-04, v0.8.3 and v0.8.4 on 2026-12-05, v0.8.5 and v0.8.6 on 2026-12-06; v0.8.0 stayed a
draft (0.8.1 superseded it).

Not proven:

- First-run Setup from nothing (choosing the game folder, making the game copy, the
  add-on downloads) clicked through by a person on a computer that never had the
  developer tools. What is known: a tester ran 0.7.7 on another computer and made a
  map, whose downloads failed (spike 78; fixed in 0.7.8, not retested there); the
  owner built and played maps with the packaged app, on his own computer and on
  another.
- Everything the speed work changed since v0.8.7 (as of 2026-12-15; nothing has been
  pushed since that tag): the release workflow has not yet built from a tag with the
  Rust step (v0.9.0 was built by a run started by hand); the v0.9.0 zip has not been
  downloaded and started; `package` has not been run since builds use worker processes; the
  native module has not been built on Linux; a build stopped from the app while its
  worker processes run has not been tried. The frozen-engine build times above are
  from 0.7.0 and are not what a build takes now (`docs/PLAN.md`, "The speed work is
  0.9.0").

## Rough edges a player will meet

- The app is not signed. Windows SmartScreen says "Windows protected your PC"; the
  player clicks "More info", then "Run anyway". Removing that needs a code-signing
  certificate.
- The app needs the Microsoft Edge WebView2 Runtime. Windows 11 has it, most Windows 10
  computers too; `README.txt` says where to get it.
- Starting the exe from inside the zip does not work; the app says to unzip first.
- The first download of a map waits on a public map server and can take minutes.
- Building a town takes 2 to 4 minutes on the developer's 24-core PC (generator 39)
  and longer on a PC with fewer cores, which has not been measured; a dense city is
  experimental and takes 10 to 15 minutes there.
