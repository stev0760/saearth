"""The story of a map with no terrain features, on the synthetic map of
``test_story_generator`` (notes are left out, they name every template not used): the
terrain gate and the variety rule must not change one byte of it. Generator 7 kept the
hashes generator 6 made; these are generator 8's, taken after its deliberate changes to
every story (a contact's first mission keeps its own briefing, no briefing or closing
line twice, the finale's takeover inside the playable map, long names giving way before
the speaker's), retaken for generator 10's (a mission's last point off every contact's
start marker, a contact's last mission never asking the player back). A change here is
a change to every map's story: bump ``story.GENERATOR_VERSION`` with it."""

from __future__ import annotations

import hashlib
import json

import pytest

from saearth.generate import story as gs
from test_story_generator import inputs

BEFORE = {
    ("short", 0): "d8d645567b50f0588f92c2a2e84beca91a837cb2e1ca6df123d097eeff98724c",
    ("short", 1): "d598cc4145c733533ecca66311907151f50ee60098d8ba3437f84f032a2a7539",
    ("short", 2): "5785c678b389e8597072d85e409bbd815aa74e0e9a193a9c89340dbd8c18a30f",
    ("medium", 0): "5b1a4c0ee01072c94825f453eea73f5eb48d41e570a508230f2e46c9ce26758a",
    ("medium", 1): "0abaca6f573de1f2d5e1880fe82a93399ccb86592efd8685c5863531ee65615c",
    ("medium", 2): "a94172da853fd5030bec1e24dcccd371088515831227e806fd7033b91c6ec14d",
    ("long", 0): "0584a0b104c21a37f1114acf2a9a431603d4dab4c2f23dd7bd671068340373ae",
    ("long", 1): "f18ad6504a051db0ed74c546e96689c42adb3cf6199eef3b7fea6a67a8d704f7",
    ("long", 2): "7f0a9c6f7e983c994cb9a6980f76d205c25daa3fac5e6371e5d9e0e97d38d091",
}


@pytest.mark.parametrize(("size", "number"), sorted(BEFORE))
def test_story_without_terrain_is_unchanged(size: str, number: int) -> None:
    r = gs.generate_story(inputs(number=number), size)
    blob = json.dumps({"m": r.missions, "c": r.chain, "s": r.skipped}, sort_keys=True)
    assert hashlib.sha256(blob.encode()).hexdigest() == BEFORE[(size, number)]
