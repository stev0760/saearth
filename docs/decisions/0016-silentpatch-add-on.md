# 0016: SilentPatch is a standard add-on, installed by default, with a skip

Date: 2026-11-27. Status: accepted by the owner on 2026-11-27 ("installed by default
with the option to skip").

## Why

SilentPatch for San Andreas (SilentPatchSA, by Adrian Zdanowicz "Silent",
CookiePLMonster/SilentPatch on GitHub) fixes bugs of the original 1.0 game. In the
owner's play-test of 2026-11-27 the stock car-explosion crash ended three sessions, and
with SilentPatch in the game copy that crash did not recur and the frame rate rose
markedly (owner's report; the game copy had SilentPatch put in by hand that evening).

## Decision

- Setup has a step "SilentPatch (recommended)" in the required checklist, after the
  runtime plugin. Its obvious button is the download (the same consent offer as
  ModLoader and the ASI loader, decision 0011): file, size, version, author, release
  page, licence, what goes into the game copy and the SHA-256 are shown first, and
  nothing is downloaded before "Yes, download and install".
- A visible "Skip this" marks the step as skipped for that game copy (a marker file
  `.saearth-skip-silentpatch` in the copy, nothing else). A skipped step counts as done
  and says "Without SilentPatch the game may crash when a car explodes, and may run less
  smoothly." "Undo skip" takes it back; installing SilentPatch later also removes it.
- Pinned release: `1.1-BUILD34.1-SA` ("2026 Update Hotfix #1"), asset
  `SilentPatchSA.zip`, 229,397 bytes, SHA-256
  `0837bbdc0548a4a952f924adefd2bb6eacc866407f153844fe1f56995668c42c`
  (`engine/src/saearth/setup/addons.py`). A newer release is adopted by a reviewed
  change to that table, as for the other add-ons.
- Installed into the game copy only, never into the user's game folder:
  `SilentPatchSA.asi` next to `gta_sa.exe`, and `SilentPatchSA.ini` only when the copy
  has none yet (the user's own settings are kept). The release's ReadMe is not copied.
- An installed SilentPatch is recognised next to the exe, in `scripts/` or in
  `plugins/` (where ASI loaders look), with its version read from the file's version
  resource ("1.1.34.1"), or named by the pinned release when the file is that
  release's own `SilentPatchSA.asi` (SHA-256 `908e1d12...b352b`).
- Needs an ASI loader; until there is one the step waits, and can still be skipped.

## Licence

SilentPatch is MIT-licensed
(https://github.com/CookiePLMonster/SilentPatch/blob/dev/LICENSE). SAndbox Earth does
not redistribute it: nothing of it is in the repository, the test fixtures or a
release bundle. The app downloads the file from its author's own GitHub release on the
user's machine, after the user agrees, as for ModLoader and Ultimate ASI Loader
(decision 0011). Our own runtime plugin coexists with it in the same game copy; making
the plugin's save redirect work alongside it is separate work.

## Not decided here

Whether a release bundle of SAndbox Earth should check for a newer SilentPatch, and
which of its options (`SilentPatchSA.ini`) we would ever change, are left open; today we
change none.
