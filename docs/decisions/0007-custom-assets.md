# 0007: User-supplied custom assets

Date: 2026-11-24. Status: accepted in principle (owner's request); not built.

## Decision

The tool supports models and textures the user makes themselves, for hand placement
and for replacing generated materials. It is a mod tool, not only a generator.

- Each map folder in the library gets an `assets/` folder for the user's own files.
- Accepted inputs: ordinary images for textures and a standard model format for
  models, converted by the engine's own writers; and ready-made game-format files
  (DFF, TXD, COL) used as they are.
- Using a custom asset is an override-log edit keyed by stable ID (place a model,
  swap a building, change a texture), so it survives regeneration.
- Sharing a map includes recipe, edits and the user's own assets. Custom assets are
  kept apart from anything derived from the game's files, and export must never pack
  stock game assets (rule 1 and rule 3 still hold).
- Custom assets count against the same limits as generated ones and go through
  preflight.

## Open points

- Which model interchange format to accept first (glTF is already the preview format
  in the design).
- How collision is made for a custom model: supplied, or generated from the mesh.
- Naming and ID allocation so custom assets cannot collide with generated ones.
