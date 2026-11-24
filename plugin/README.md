# Runtime plugin

A C++ ASI plugin loaded into the game. It will read a map's runtime JSON (backdrop,
boundary rules, mission deck) and write a log. Right now it is a stub that proves the
toolchain: it writes `saearth-runtime.log` next to the game executable, one line when
the plugin is loaded and one when the game has initialised.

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

## Try it

    python tools/dev.py plugin --install
    python tools/dev.py workcopy launch

Then read `saearth-runtime.log` in the work copy. The work copy needs an ASI loader
(see `docs/dev-setup.md`).

## Notes

- The plugin targets the 1.0 US executable only, like the rest of the project.
- CLEO 5 SDK integration (custom script commands) comes later.
- Never copy the built `.asi` into the main game install; only into the work copy.
