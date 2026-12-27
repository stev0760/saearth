"""The story of a map with no terrain features is the story generator 6 made: the
templates moved into ``saearth.generate.story_templates`` and the terrain gate must not
change one byte of it (hashes taken before the move, on the synthetic map of
``test_story_generator``; notes are left out, they name every template not used)."""

from __future__ import annotations

import hashlib
import json

import pytest

from saearth.generate import story as gs
from test_story_generator import inputs

BEFORE = {
    ("short", 0): "f465f0d607ed7cc4c880a6fc908a8c3b2e6c1f3b5b73b159d30477c2ecca068d",
    ("short", 1): "76e688946081bc7af219458b5fdfecaabc61cc6e8170bef384d279e7ddb9b351",
    ("short", 2): "522bc58faf471b134b1146a8f89459e8a65815103d3dbbc759bad84ef5ad3b69",
    ("medium", 0): "2302c0f9eae3aeb18c3f6db96d7fe014328edef5f1026950d64bbae442ce33ab",
    ("medium", 1): "99093ae396591d189293ece575faed5ac3a7a85d6d4f3487aa914f8b3542fad2",
    ("medium", 2): "2359e037e876d3a943752661e171e96188a3956aa29c26af9963cce52a415369",
    ("long", 0): "f648295d0ed1a29eba2d43855dd48040b34b973f823fd9bdd2df36de927b756c",
    ("long", 1): "91fca5b18818e6ed2514cc03736bd940e4a72481a6106fc34c3521188080d066",
    ("long", 2): "973a56e2a53e04ee3da11e85a211ab82a1ad223c0201ba4822f4f678aa591976",
}


@pytest.mark.parametrize(("size", "number"), sorted(BEFORE))
def test_story_without_terrain_is_unchanged(size: str, number: int) -> None:
    r = gs.generate_story(inputs(number=number), size)
    blob = json.dumps({"m": r.missions, "c": r.chain, "s": r.skipped}, sort_keys=True)
    assert hashlib.sha256(blob.encode()).hexdigest() == BEFORE[(size, number)]
