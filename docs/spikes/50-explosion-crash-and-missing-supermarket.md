# Spike 50: the crash after a car exploded, and the supermarket that was not there

Date: 2026-11-27, evening. **Offline only:** the owner was playing Bellefonte, so no game
was launched and nothing in `local/work-copy` or `local/library` was changed (read only).

Words used:

- **proven**: shown by the exe's code, the logs or the build's files;
- **inferred**: my reading, not checked in game.

Sources:

- the owner's crash logs, saved by the coordinator to `local/hold-crash-nf/`
  (`saearth-runtime.log`, `modloader.log`);
- reports 113 to 117 in `local/work-copy/saearth-reports.txt` and their pictures
  (read-only copies converted in the scratchpad);
- the a39b988 build of `rural-test` in the library;
- the exe, disassembled with capstone in a scratch venv;
- gta-reversed and SilentPatch's source (MIT), both as documentation.

## Result in short

1. **The crash is a known bug of the 1.0 exe itself**, triggered by a car explosion. It
   can happen on every map and in the stock game.
   - The exe allocates some collision data without clearing its shadow fields.
   - The realtime-shadow pass for objects then reads a garbage shadow mesh.
   - SilentPatch fixes it by clearing those fields at allocation ("Fixed a crash on car
     explosions", its SA changelog).
   - Our map, plugin pools and files play no part: **proven** for the faulting code
     path; the explosion as the trigger is **inferred** from the owner's account and
     SilentPatch's note.
   - Fix (uncommitted): the plugin points the exe's one call of the object shadow pass
     at an empty function, after checking the call's bytes. Vehicles keep their
     realtime shadows; objects lose theirs.
2. **The missing supermarket** is a build rule, **proven** from the build's files.
   - A Pay 'n' Spray pick stands inside the 21,653 m2 footprint of the strip of shops
     (OSM way 53720580).
   - The stock body-shop set (164 m2) replaced the whole footprint, so its walls, roof
     and collision were left out.
   - The tenant name boards still stood on its wall line, at the height of a floor
     taken from the highest ground under it, about 12 m above the low end. That is the
     row of floating boards, with nothing to ride into, in reports 115 to 117.
   - Fix (uncommitted, with a test): the set replaces a footprint only up to 4 times
     its own size.
3. **Reports 113 and 114** (the Ammu-Nation): **not diagnosed**, see section 3.

## 1. The crash

### The fault (proven)

`FAULT code=C0000005 addr=0040F64C read target=000004B0`, with eax=0 and edx=0x4B0. The
stack holds 0x7104C3 and 0x711E46.

| Address | Function (gta-reversed names; disassembled from the work copy's exe) |
|---|---|
| 0x40F640 to 0x40F64C | `CCollisionData::GetShadTrianglePoint`: `edx = colData->m_pShadowVertices` ([ecx+0x28]); `eax = index * 6`; read `[eax + edx]` |
| 0x7104BE, return 0x7104C3 | `CStencilShadows::RenderForObject` (0x710310): for the object's col data (`CEntity::GetColModel()->m_pColData`) it loops `i < m_nNumShadowVertices` ([+0x24]) calling `GetShadTrianglePoint(i)` |
| 0x711E41, return 0x711E46 | `CStencilShadows::Process` (0x711D90): calls `RenderForObject` for each stencil shadow object of type OBJECT (vehicles go to `RenderForVehicle`) |

At the fault, eax=0 means the very first shadow vertex. The shadow-vertex pointer itself
is **0x000004B0**, not a heap address. `RegisterStencilShadows` (0x711760) takes an
object when its col data has `bHasShadowInfo` (bit 0x4 of byte +7) set. So the object
carried collision data whose shadow flag, count and pointer were garbage.

### What leaves those fields garbage (proven from source; inferred for this crash)

- In the exe, the collision data made by `CColModel::AllocateData` (0x40F870) and by the
  two `new CCollisionData` sites (0x40F740, 0x40F810) does not clear `bHasShadowInfo`,
  the shadow counts or the shadow pointers.
- SilentPatch's SA source has the fix `UnitializedCollisionDataFix`, under the comment
  "Car explosion crash with multimonitor / Unitialized collision data breaking stencil
  shadows". It hooks those three allocations and clears the fields.
- CrashInfo's list of 1.0 US crashes gives 0x0040F64C too, with the advice to lower
  the effects quality. Stencil shadows run only at high quality
  (`GraphicsHighQuality`).
- **Inferred:** a car blowing up makes objects (its flying parts) whose collision data
  comes from those allocations. With leftover memory, the shadow pass reads a garbage
  mesh.

### Is it ours? (proven: no)

- The fault is in the exe's own shadow code, on collision data the exe allocated.
- Our map's COL files carry no shadow mesh at all. An audit of every COL entry in the
  Rural Test build (`roadsigns.col` 318, `terrain.col` 1,661, `garagepads.col` 10)
  found `nShdwFaces` = 0 and flag 16 clear everywhere. The writer never writes one
  (`writers/col.py`).
- Our plugin's pools (dummy 4,000, double-link nodes 8,000), `object.dat` and the
  slim base do not touch that code path.
- So it can happen on every map, and in the stock game with high effects. Stock players
  meet it rarely ("multi-monitor" in SilentPatch's note).

### The fix (uncommitted)

`plugin/src/main.cpp`, `SkipObjectStencilShadows()`, called beside `RaiseLimits()`:
- The bytes at 0x711E41 must be `E8` with a target of 0x710310. Only then is the call
  pointed at `NoObjectStencilShadow`, which draws nothing and returns false.
- Anything else there: nothing written, and the log says so.
- Logged when done: `object shadows: realtime object shadows off (car explosion crash
  at 0x40F64C, ...); vehicles keep theirs`.
- Built: `plugin/build/saearth.asi` md5 `ce37fb32`. It also holds spike 49's raised
  double-link pool and spike 48's test-only menu driver. **Not installed** (the owner is
  playing).

The cost: no realtime shadows under flying car parts and the few stock objects with a
shadow mesh. Static shadows, vehicle shadows and every map's look are unchanged.

A full port of SilentPatch's allocation fix would keep those shadows. It would need the
three functions' addresses followed through this exe's protection jumps (all three start
`jmp 0x15xxxxx`) and testing in game. If the owner wants it later, it can be done; it
is not done here.

**How to prove it in game (part 2):**
1. Install `ce37fb32` and check the log line above.
2. With the effects quality at high (the owner's setting), spawn cars in a street and
   blow up ten of them with the harness, for example `give 35 10` and `aimfire` at
   them, or launch them off a drop.
3. Stand within 20 m at day (shadows on) and log FAULT lines.
4. For a control, the same with the plugin built without the fix. It may not crash in
   any given run: the garbage is luck.

## 2. The supermarket (proven)

**The footprint.**
- `a map feature`, `a map feature`, `building=yes`, no
  use tags, **21,653 m2**.
- A strip of shops about 360 m long, from (963, 2822) to (1175, 2529).
- Typed `commercial` by its land use. Not dropped by the building model, not cleaned
  out, and it triangulates (`local/five/supermarket.py`, `super2.py`, `super3.py`).

**Why it is not drawn.**
- The build placed the stock Pay 'n' Spray set (`sw_SHED02`, `ce_spray`,
  `CE_spraydoor1`) at (1054.5, 2613.8), inside that footprint: the pick
  `pay_n_spray_2` (1047.1, 2611.5) in the places file.
- `spray_garages.place_garage_sets` replaces the picked footprint whatever its size. The
  pipeline then passes it as `replaced` to `build_building_meshes`, which leaves out its
  mesh and collision.
- Tile model `sae_t544` holds no wall or roof faces on that outline. The only faces
  there are about 150 small upright quads at z 240.7 to 242.0: the name boards
  (`local/five/inside_tex.py`, `tilecover.py`).
- The boards stand at the building's `Standing` height: floor = the highest ground under
  the footprint, about 240.5 at the south-east end. At the north-west end the ground is
  about 228, so the boards hang about 12 m up. There is no wall behind them and no
  collision, as the owner saw.
- The 24/7 pick in the same building had no front (`building not drawn` in the
  matched-shops line).

**In the other maps (proven, `local/five/spray_audit.py`).** Every placed stock spray
set, with the footprint it replaced as a multiple of the set's 164 m2:

| Map | Sets on footprints, size against the set |
|---|---|
| rural-test | 3.7, 3.8, **132**, 1.4 |
| lock-haven-pa | 3.1, 2.7, 1.5, **7.1** (1,172 m2), one on open ground |
| kiruna | **15.4** (2,525 m2), 2.9, **8.1** (1,325 m2), **10.6** (1,742 m2), one on open ground |
| bellefonte-pa | 1.7, 3.4, 3.0, 0.7, 1.3, 2.5 |
| cochem | 2.2, 2.5, 2.1 |

So Lock Haven has one case and Kiruna three of a large building missing behind a small
body shop. The stock exterior stand-ins of the business stage (Ammu-Nation, Cluckin'
Bell, barns) are fitted by size (size error at most 0.35) and replaced only lots of 1.0
to 2.8 times 164 m2 in Rural Test: not affected.

**The fix (uncommitted, main tree):**
- `generate/spray_garages.py`: `REPLACE_MAX_FACTOR = 4.0`. A pick whose building is
  more than 4 times the set's own footprint keeps its building. The pick is listed as
  unplaced ("its building (N m2) is K times the stock garage; the building stays"), and
  the pipeline's existing fallback (the forecourt garage box) takes it.
- The factor separates the measured cases cleanly: body shops 0.7 to 3.8 times; the
  rest 7 to 132 times.
- Test: `test_spray_garages.py::test_a_building_far_larger_than_the_set_is_not_replaced`
  checks a 7,200 m2 footprint unplaced with the reason, and one just under the limit
  still replaced.
- `python tools/dev.py check` passes: 1,744 passed, 13 skipped.
- **Needs a rebuild** of Rural Test, Lock Haven and Kiruna to take effect. Generator
  version not bumped.

**How to prove it in game after the rebuild:**
1. Rural Test, teleport to (1000, 2760), noon.
2. The strip of shops stands with walls and a roof, and the bike stops at its wall.
3. No boards float in the air.
4. The Pay 'n' Spray pick `pay_n_spray_2` gets the forecourt box instead of the stock
   shed: check its places line and that the box works.
5. The same at Lock Haven (345, 662) and Kiruna (-1140, -204), (1493, -945),
   (1114, -2672).

## 3. Reports 113 and 114 (not diagnosed)

At (239.3, 1322.5) the owner sees a huge blank brick wall with an Ammu-Nation front, a
black door-height slot beside the door, and a black strip floating in a wall.

What the files show (proven):
- The stock exterior `cunts_ammun` stands in the 165 m2 footprint `a map feature...` at
  (233.1, 1331.6), with a size error of 0.00.
- The shop's pick `ammu_nation_0` is at (243.6, 1336.5).
- The other buildings within 40 m are 490 and 278 m2 machine-derived footprints.

Whether the big wall is that stock model, a neighbour, or a generated front was not
settled offline. **Inferred:** the dark slot is the stock model's own door recess, whose
interior is reached through the shop's entry marker, not drawn behind the door. To look
at in game: (239, 1322) at noon, the camera on the wall and the slot; the `near`
command lists which models are there.

## Files

- `plugin/src/main.cpp`: `SkipObjectStencilShadows` (and the uncommitted changes of
  spikes 48 and 49). Built `plugin/build/saearth.asi` md5 `ce37fb32`; not installed.
- `engine/src/saearth/generate/spray_garages.py`: `REPLACE_MAX_FACTOR`.
- `engine/tests/test_spray_garages.py`: the new test.
- Scripts in `local/five/`:
  - `supermarket.py`, `super2.py`, `super3.py`: the footprint and its class;
  - `tilecover.py`, `inside_tex.py`: the model faces;
  - `spray_audit.py`, `standin_audit.py`: the five builds.
- Disassembler: a scratch venv in the session's scratchpad (capstone), not in the repo.
