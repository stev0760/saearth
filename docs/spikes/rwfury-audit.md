# rwfury 0.6.1 audit

Date: 2026-11-23. Library: `rwfury` 0.6.1 (MIT, pure Python, no dependencies), as
installed in `.venv`. Game data: the developer's SA PC 1.0 US install, read only.
Round-trip output went to the OS temp directory, never into the repo or the install.

The question: what can rwfury really read and write for the formats phase 0 and phase 1
need, and what do we have to write ourselves?

## How this was checked

Two kinds of evidence are kept apart below:

- **Ran**: throwaway scripts (kept out of the repo) read every relevant stock file in
  `models/gta3.img` (16316 entries: 12964 DFF, 2759 TXD, 216 COL, 64 nodes*.dat),
  `models/coll/*.col` and `data/Paths/NODES*.DAT`. They wrote each file back with
  rwfury into a temp folder, read it again and compared the results. Byte comparisons
  were made against the file's own length, without the 2048-byte IMG sector padding.
- **Read**: findings from reading rwfury's source only, without a run to confirm them.

## Summary

| Format | Read | Write | Round trip (ran) | Our plan |
|---|---|---|---|---|
| DFF (static) | yes | partial (low level) | 0 / 12964 byte-identical as is; 11955 / 12964 byte-identical once the dropped plugins and junk fields are normalised; 12964 / 12964 structurally equal | rwfury serialises; we build the object and compute flags, bounds, bin mesh |
| COL 1-3 | yes (1 file failed) | yes for COL3 layout, no validation | 7205 / 8255 gta3.img models byte-identical after name normalisation; 218 / 218 files structurally equal | rwfury serialises; we validate and compute bounds |
| IMG v2 | yes | yes, with silent truncation | 200-entry subset: names and data equal | own writer (small), rwfury used to read back in tests |
| nodes*.dat | yes | yes (serialisation only) | 128 / 128 byte-identical | rwfury for bytes; building the graph is ours |
| TXD | yes | **no** | not possible | own writer, including DXT compression |

## DFF

| | |
|---|---|
| Read | Yes. Ran: 12964 / 12964 stock DFFs parse, all RW 3.6.0.3 (`0x1803FFFF`). |
| Write | Partial. `Dff.to_file` serialises whatever object it is given; it derives nothing. |
| Round trip (ran) | 0 / 12964 byte-identical as is. 12964 / 12964 equal on frames, geometry flags, vertex/triangle/material counts, material texture names and colours, atomics. A deeper check on every 40th file (325 files) also compared positions, normals, UVs, prelit and night colours, triangles, bounding sphere and bin-mesh indices: 325 / 325 equal. Byte level: the stock chunk tree was rebuilt without the chunks rwfury drops (list below), with recomputed sizes and with four junk or lost fields normalised. These were the unused pointer in the material struct, bytes after the NUL in string chunks, the pointer rwfury stores as 1 in the night-colour plugin, and the texture filter flags. The rewrite then equals that rebuild byte for byte for 11955 / 12964 files. Of the other 1009, 441 have the same length (one seen cause: non-zero frame matrix flags such as `0x20003`, written as 0) and 568 are shorter (data lost that was not traced further). |
| Entry points | `Dff.from_file`, `Dff.from_bytes`, `Dff.to_file`; models `DffFrame`, `DffGeometry`, `DffMaterial`, `DffAtomic`, `BinMeshPLG`, `BinMeshSplit`. |

Usage:

```python
from rwfury import BinMeshPLG, BinMeshSplit, Dff, DffAtomic, DffFrame, DffGeometry, DffMaterial

dff = Dff()
dff.rw_version = 0x1803FFFF
dff.frames = [DffFrame(name="sae_tile", parent=-1)]
dff.geometries = [DffGeometry(flags=0x2A, vertices=verts, triangles=[(a, b, c, 0), ...],
    vertex_colors=cols, materials=[DffMaterial()], bounding_sphere=(x, y, z, r),
    bin_mesh=BinMeshPLG(flags=0, splits=[BinMeshSplit(0, flat_indices)]))]
dff.atomics = [DffAtomic(frame_index=0, geometry_index=0, flags=5)]
dff.to_file("sae_tile.dff")
```

Gaps and bugs:

- Chunks dropped on read and therefore lost on rewrite (ran, 325-file sample): the
  breakable plugin `0x253F2FD` (present on every stock static geometry; the 8
  differing files inspected were each 16 bytes shorter, which is one such chunk),
  right-to-render `0x1F` (19 files),
  atomic-level material effects `0x120` (9), pipeline set `0x253F2F3` (6), and some
  struct chunks inside those (7).
- Nothing is derived on write (read): geometry flags and `num_uv_sets` are written as
  given, and a flag without matching data corrupts the file. The bounding sphere is
  not computed. No bin mesh is generated. `DffAtomic.flags` defaults to 0, while every
  sampled stock atomic has 5 (collision test + render).
- The frame struct's matrix flags field is always written as 0 (read). This matches
  1516 of 1543 sampled stock static models.
- The material list reader skips the per-slot index array and only collects the
  material chunks it finds (read). A slot that references an earlier material (index
  other than -1) has no chunk of its own, so the material list would come out short
  or misaligned. The writer writes -1 for every slot. This does not affect our writer.
- Texture filter and addressing flags are discarded on read and always written as
  `0x1106` (ran: stock uses `0x1106` 41505 times, `0x11106` 13610, `0x11102` 10122).
- The reader checks format with `assert` (read), so a malformed file under `python -O`
  fails later and less clearly.
- Winding (ran): on stock models, the face normal of rwfury's `(v1, v2, v3)` agrees
  with the stored vertex normals in 20069 of 20170 sampled triangles. That makes it
  the counter-clockwise front-face order. The expanded bin-mesh indices agree too
  (10953 of 11020).
- Stock static models (ran, 1543 sampled): geometry flags mostly `0x2F` (tristrip,
  positions, textured, prelit, light). Bin mesh is always a triangle strip (flags 1).
  94% carry night vertex colours, and 98% have one frame named after the file.
- Speed (ran): reading and rewriting all 12964 DFFs took 128 s.

## COL

| | |
|---|---|
| Read | Yes for COL1, COL2, COL3. Ran: 218 of 219 files read (8261 models: 6 COL1, 762 COL2, 7493 COL3). `models/coll/peds.col` (COL1) fails with `struct.error: unpack requires a buffer of 12 bytes`; the cause was not investigated. |
| Write | Yes. `Col.to_bytes` reproduces the stock COL2/3 layout (offsets, ordering, padding). |
| Round trip (ran) | 218 / 218 files structurally equal: names, versions, sphere/box/face/face-group/shadow counts, every face, every vertex and the bounds. Per model, byte-identical after zeroing the bytes after the name terminator: 7205 / 8255 (the 216 gta3.img files; the `models/coll` files were not part of this byte count). |
| Entry points | `Col.from_file`, `Col.from_bytes`, `Col.to_bytes`, `Col.to_file`; `ColModel`, `ColFace`, `ColBounds`, `ColSphere`, `ColBox`, `ColFaceGroup`, `ColMaterial`. |

Usage:

```python
from rwfury import Col, ColBounds, ColFace, ColModel

model = ColModel(name="sae_tile", version=3,
    bounds=ColBounds(center=c, radius=r, min=lo, max=hi),
    vertices=[(x, y, z), ...],
    faces=[ColFace(a=0, b=2, c=1, material=0, light=15), ...])
col = Col()
col.models = [model]
data = col.to_bytes()
again = Col.from_bytes(data).models[0]
```

Byte differences explained (ran):

- 8251 models: stock files have leftover bytes after the NUL in the 22-byte name field.
  rwfury writes zeros. This is harmless.
- 190 models: stock shadow-only models have flags `0x10`, while rwfury also sets
  "not empty" (`0x12`).
- 856 models: the first difference is in the data area. This was not traced further;
  the structural comparison of all faces and vertices still matched.
- 4 models: the rewrite is shorter. The reader infers the vertex count from the
  highest face index, so unreferenced trailing vertices are dropped. This was checked
  on `law2_4.col`: the vertex block has room for 213 vertices and the faces use 212.

Gaps and bugs:

- Vertices are packed as int16 in 1/128 m and silently clamped to about ±256 m (read,
  `_pack_vertices_v23`). A terrain tile whose heights are absolute metres above the
  datum will be flattened without warning. Our writer raises instead, so tiles need a
  local origin that includes Z.
- Names are silently cut to 21 characters (read).
- Bounds are not computed, and face groups are not generated (read). In stock files
  (ran, 431 sampled COL3 models with faces), every model with more than 80 faces has
  face groups and none with 80 or fewer does. Face groups make collision lookups
  faster but are not required; their effect on large terrain tiles is untested.
- Face winding (ran): for near-horizontal stock COL faces, `(b - a) x (c - a)` points
  down for 87546 faces and up for 5688. So stock COL faces are stored in the opposite
  order to DFF triangles.
- Face light byte (ran, sample): most common stock values are 15, 47, 31, 63 and 111.
  Their in-game meaning was not checked.

## IMG v2

| | |
|---|---|
| Read | Yes. Ran: `gta3.img` opens as version 2 with 16316 entries; entries used above read fine. |
| Write | Yes (`Img.create_v2`), with the issues below. |
| Round trip (ran) | First 200 entries of `gta3.img` written to a temp archive and read back: names, order and (padded) data equal. |
| Entry points | `Img.from_file`, `Img.list_files`, `Img.find`, `Img.read`, `Img.extract`, `Img.create_v2`. |

Usage:

```python
from rwfury import Dff, Img

img = Img.from_file("gta3.img")
entry = img.find("countn2_1.col")     # case-insensitive, None if missing
data = img.read("some_model.dff")     # padded to a 2048-byte multiple
dff = Dff.from_bytes(data)
Img.create_v2({"a.dff": dff_bytes, "a.col": col_bytes}, "out.img")
```

Gaps and bugs:

- A 34-character name was silently truncated to 23 characters, losing its extension
  (ran).
- `create_v2` takes a dict, so it cannot report duplicates, and it does not check
  names that differ only in case (read).
- It writes the sector count into both u16 size fields (read). All 16316 stock entries
  have 0 in the second field (ran). The game behaviour with a non-zero second field
  was not tested.
- `read()` and `ImgEntry.size` are sector-rounded, so the real file length is lost
  (ran: a 1-byte entry reads back as 2048 bytes). This is harmless for RW and COL data,
  which carry their own sizes.
- Each `read()` reopens the archive file (read).
- An empty archive is 2048 bytes (ran).

## nodes*.dat (paths)

| | |
|---|---|
| Read | Yes. Ran: all 64 `data/Paths/NODES*.DAT` and the 64 `nodes*.dat` inside `gta3.img` (the img copies equal the loose files). |
| Write | Yes, as serialisation of an already complete node table (`SaPathFile.to_bytes`). |
| Round trip (ran) | 128 / 128 byte-identical and structurally equal. |
| Entry points | `SaPathFile.from_file`, `SaPathFile.from_bytes`, `to_bytes`, `to_file`, `validate`, `get_link_records`, `links_for_node`, `area_origin`; models `PathNode`, `NaviNode`, `PathLink`, `NaviLink`. |

Usage:

```python
from rwfury import NaviLink, PathLink, PathNode, SaPathFile

pf = SaPathFile(area_id=27)
node = PathNode(position=(x, y, z), link_id=0, area_id=27, node_id=0, path_width=0)
node.link_count = 1
pf.vehicle_nodes = [node, ...]
pf.links = [PathLink(area_id=27, node_id=1), ...]
pf.navi_links, pf.link_lengths, pf.intersection_flags = [...], [...], [...]
pf.to_file("nodes27.dat")
```

Gaps and bugs:

- It is a codec, not a path compiler (read). Everything that makes a file the game
  accepts is ours to produce: vehicle-then-ped node ordering, per-node link ranges
  (at most 15 links), cross-area links, navi nodes and their directions and lane
  counts, link lengths, flood-fill groups, heuristic cost and node flags. Spike 4 will
  test that.
- Packers clamp silently instead of raising (read): positions to int16 in 1/8 m,
  link lengths and widths to 0..255, ids to u16.
- Defaults compared with stock (ran): the default section-4 filler equals the stock
  one in 64 / 64 files. The default 384 zero trailing bytes match 43 / 64 stock files;
  21 have non-zero trailing bytes. Stock nodes carry non-zero `mem_address` values
  (runtime pointers), while new nodes get 0. None of this was checked in game.
- The fastman92 formats were read in source only; there are no such files to test.

## TXD

| | |
|---|---|
| Read | Yes. Ran: 2759 / 2759 TXDs in `gta3.img` parse (textures: 23492 DXT1, 1645 DXT3, 867 uncompressed or palettised). `to_rgba()` decoded 55 / 55 sampled textures to the expected size. |
| Write | **No.** `Txd` has no `to_file` or `to_bytes`, and there is no DXT encoder (read, confirmed with `dir(Txd)`). |
| Round trip | Not possible. |
| Entry points | `Txd.from_file`, `Txd.from_bytes`, `TxdTexture.to_rgba`, `Txd.export_to_dds` (DDS export not run). |

Usage (read only):

```python
from rwfury import Img, Txd

txd = Txd.from_bytes(Img.from_file("gta3.img").read("some_model.txd"))
for tex in txd.textures:
    print(tex.name, tex.width, tex.height, tex.compression_name, tex.mipmap_count)
    levels, has_alpha = tex.to_rgba()   # RGBA bytes per mip level
```

The handoff assumed TXD is read-only, and that is correct. A TXD writer (texture
native PC, D3D9 DXT1 / DXT5 with mipmaps) and a DXT encoder are ours to write.

## What the engine writers do with this

See `engine/src/saearth/writers/`:

- `dff.py`: builds the rwfury `Dff` object and serialises it with rwfury. It derives
  the geometry flags (always positions + light; prelit, normals, textured and
  modulate when given). It also computes the bounding sphere, writes a triangle-list
  bin mesh, sets atomic flags 5 and names one identity frame after the model.
- `col.py`: builds an rwfury `ColModel` and serialises it with rwfury. It raises on
  vertices outside ±256 m, on counts over 65535 and on bad names or materials. It
  computes bounds from the quantised vertices, drops unreferenced vertices and stores
  counter-clockwise input in the stock face order.
- `img.py`: its own writer, using the stock layout (second size field 0). It sorts by
  name, rejects duplicates, long names and empty files, and pads to 2048 bytes.

Open for in-game checks (spikes 1 and 5): a triangle-list bin mesh where stock uses
strips, models without the breakable and night-colour plugins, and the COL face light
default (15).
