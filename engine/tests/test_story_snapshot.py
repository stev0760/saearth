"""The story of a map with no terrain features, on the synthetic map of
``test_story_generator`` (notes are left out, they name every template not used): the
terrain gate and the variety rule must not change one byte of it. Generator 7 kept the
hashes generator 6 made; these are generator 8's, taken after its deliberate changes to
every story (a contact's first mission keeps its own briefing, no briefing or closing
line twice, the finale's takeover inside the playable map, long names giving way before
the speaker's). A change here is a change to every map's story: bump
``story.GENERATOR_VERSION`` with it."""

from __future__ import annotations

import hashlib
import json

import pytest

from saearth.generate import story as gs
from test_story_generator import inputs

BEFORE = {
    ("short", 0): "c5fd6b1248b0e6242850cb17eea159ca41969bc9062563cbb858d17e28130b72",
    ("short", 1): "90e7d9019bcdd12f80044447ee877f02e8583d841458a136d18d340f1216549a",
    ("short", 2): "e547febef7ae0c47d7d4192b8ed652fffc32d5e002eb0cf1d757ef2169d0a906",
    ("medium", 0): "3fe3142437d06a305eba997888edb012d7fde9870a4d16acd4f60d6f76d58d75",
    ("medium", 1): "5da1cf172d0797fe142e5e7a2fe6b5087e4e35fe7d6d7f89b6b1fd1f8eac8158",
    ("medium", 2): "8019c48ff9078345cf55a170c837d5adac992e49131433cf04b6cde854e3e70c",
    ("long", 0): "b15bfc41b257183f15d0032b842e10c898512d2c99c67f8579ed878439052950",
    ("long", 1): "82b880ff157efa99cd128f36a9e14f6671ad3b9ff49f64f039d7058b6fd14519",
    ("long", 2): "aa6babaf0779b5c5b56464671c18bea8c561501b6e360f6f8d8e179e85c3b92f",
}


@pytest.mark.parametrize(("size", "number"), sorted(BEFORE))
def test_story_without_terrain_is_unchanged(size: str, number: int) -> None:
    r = gs.generate_story(inputs(number=number), size)
    blob = json.dumps({"m": r.missions, "c": r.chain, "s": r.skipped}, sort_keys=True)
    assert hashlib.sha256(blob.encode()).hexdigest() == BEFORE[(size, number)]
