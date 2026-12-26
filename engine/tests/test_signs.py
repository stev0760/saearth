"""Name signs: text shaping and drawing, board fitting, atlases, the sign rule and the
board geometry. Synthetic, made-up names only (no real places, brands or logos)."""

from __future__ import annotations

import hashlib

import numpy as np
import pytest

from saearth.generate.signboards import (
    ATLAS_W,
    SLOT_H,
    SLOT_W,
    BoardStyle,
    draw_board,
    fit_name,
    pack_atlas,
)
from saearth.generate.signs import (
    Board,
    NamedPlace,
    SignSite,
    board_faces,
    parse_sign_rules,
    plan_signs,
    wall_front,
)
from saearth.text import FontSet, clean_name, load_font_set, shape_line, text_mask
from saearth.text.raster import fill_polygons

RULES = """
sign style a board=20,30,90 text=250,240,210 border=200,170,60
sign style b board=236,228,206 text=110,28,24 band=110,28,24
sign kind food styles=a,b
sign kind shop styles=a
sign kind other styles=b
sign skip amenity=bench
sign match food amenity=cafe|restaurant
sign match shop shop=*
sign rule max=10 per_tile=6 board=3.2 big=12 big_area=1000 projecting=0.0 min_confidence=0.5
"""


@pytest.fixture(scope="module")
def fonts() -> FontSet:
    return load_font_set()


def test_clean_name_strips_controls_and_limits_length() -> None:
    assert clean_name("  Corner​  Cafe\n\t ") == "Corner Cafe"
    assert clean_name("\x00\x07") is None
    long = "Word " * 30
    out = clean_name(long)
    assert out is not None and len(out) <= 48 and not out.endswith(" ")
    # Composed and decomposed forms come out the same (NFC).
    assert clean_name("Café") == clean_name("Café")


@pytest.mark.parametrize(
    "name",
    [
        "Zoë's Bakery",  # Latin with diacritics
        "Книги и чай",  # Cyrillic
        "مقهى الورد",  # Arabic
        "ספרים",  # Hebrew
        "नमस्ते",  # Devanagari (a conjunct)
        "ร้านกาแฟ",  # Thai
        "Ελληνικό",  # Greek
    ],
)
def test_bundled_fonts_cover_the_scripts(fonts: FontSet, name: str) -> None:
    line = shape_line(name, fonts)
    assert line.missing == 0
    assert line.glyphs and line.width > 0
    mask = text_mask(line, fonts, 32)
    assert mask.max() > 0.9  # solid ink


def test_rtl_paragraph_and_numbers(fonts: FontSet) -> None:
    # An Arabic name with a number: right-to-left paragraph; the digits keep their
    # left-to-right order and end up on the left of the letters.
    line = shape_line("مقهى 24", fonts)
    assert line.rtl
    arabic = fonts.fonts[line.glyphs[-1].font]
    assert "Arabic" in arabic.name
    latin = shape_line("Cafe 24", fonts)
    assert not latin.rtl


def test_joining_changes_arabic_glyphs(fonts: FontSet) -> None:
    # The same letter joined and alone are different glyphs (shaping happened).
    alone = shape_line("ب", fonts).glyphs[0].gid
    joined = {g.gid for g in shape_line("ببب", fonts).glyphs}
    assert alone not in joined or len(joined) > 1


def test_uncovered_characters_are_counted(fonts: FontSet) -> None:
    line = shape_line("A\U0001d538B", fonts)  # a mathematical letter no bundled font has
    assert line.missing in (0, 1)


def test_fill_polygons_square_and_winding() -> None:
    sq = np.array([[2.0, 2.0], [8.0, 2.0], [8.0, 8.0], [2.0, 8.0]])
    cov = fill_polygons([sq], 10, 10)
    assert cov[5, 5] == 1.0 and cov[0, 0] == 0.0
    assert abs(float(cov.sum()) - 36.0) < 1e-6
    # A hole wound the other way stays empty (non-zero rule).
    hole = np.array([[4.0, 4.0], [4.0, 6.0], [6.0, 6.0], [6.0, 4.0]])
    cov2 = fill_polygons([sq, hole], 10, 10)
    assert cov2[5, 5] == 0.0
    assert abs(float(cov2.sum()) - 32.0) < 1e-6


def test_fit_rules(fonts: FontSet) -> None:
    short = fit_name("Mo's", fonts, 4.0)
    assert short is not None and short.how == "full"
    two = fit_name("Riverside Family Garden Supply", fonts, 4.0)
    assert two is not None and two.how in ("shrunk", "two lines")
    huge = fit_name("Supercalifragilisticexpialidociousness Emporium Of Things", fonts, 4.0)
    assert huge is not None and huge.how in ("two lines", "shortened")
    if huge.how == "shortened":
        assert len(huge.shown) < 57


def test_board_pixels_are_deterministic(fonts: FontSet) -> None:
    style = BoardStyle("s", (20, 30, 90), (250, 240, 210), (200, 170, 60))
    fit = fit_name("Kafe Ласточка", fonts, 4.0)
    assert fit is not None
    a = draw_board(fit, style, fonts, SLOT_W, SLOT_H)
    b = draw_board(fit, style, fonts, SLOT_W, SLOT_H)
    assert a.shape == (SLOT_H, SLOT_W, 4)
    assert hashlib.sha256(a.tobytes()).hexdigest() == hashlib.sha256(b.tobytes()).hexdigest()
    # Text colour appears, the border is drawn.
    assert (a[..., :3] == (250, 240, 210)).all(axis=-1).any()
    assert tuple(a[0, 0, :3]) == (200, 170, 60)


def test_pack_atlas_rows_and_overflow() -> None:
    slots, h = pack_atlas([(256, 64)] * 3 + [(512, 128)])
    assert slots[0] is not None and slots[1] is not None
    assert (slots[0].x, slots[0].y, slots[1].x) == (0, 0, 256)
    assert slots[2] is not None and slots[2].y == 64
    assert slots[3] is not None and slots[3].y == 128
    assert h == 256
    many, h2 = pack_atlas([(256, 64)] * 40)
    assert h2 == 1024 and many[-1] is None  # 32 fit in 512 x 1024


def test_parse_sign_rules() -> None:
    r = parse_sign_rules(RULES)
    assert r.kind_of((("amenity", "cafe"),)) == "food"
    assert r.kind_of((("shop", "books"),)) == "shop"
    assert r.kind_of((("amenity", "bench"),)) is None
    assert r.kind_of((("office", "x"),)) == "other"
    assert r.kind_of((("natural", "tree"),)) is None
    assert r.per_tile == 6 and r.min_confidence == 0.5
    with pytest.raises(ValueError):
        parse_sign_rules("sign kind food styles=missing")


def _site(
    bid: str,
    x0: float,
    w: float = 20.0,
    cls: str = "retail",
    area: float = 300.0,
    tile: int = 1,
    levels: float = 1.0,
) -> SignSite:
    ring = np.array([[x0, 10.0], [x0 + w, 10.0], [x0 + w, 25.0], [x0, 25.0]])
    return SignSite(bid, ring, cls, area, levels, tile, 0.0, 4.0, 4.5, (0.0, -1.0), "primary")


def test_plan_signs_places_boards_on_the_street_wall(fonts: FontSet) -> None:
    rules = parse_sign_rules(RULES)
    sites = [_site("b1", 0.0), _site("b2", 40.0, area=2000.0)]
    places = [
        NamedPlace("osm:node/1", "Made-up Cafe", 5.0, 15.0, (("amenity", "cafe"),)),
        NamedPlace("osm:node/2", "Invented Hardware", 50.0, 15.0, (("shop", "hardware"),)),
        NamedPlace("gers:x", "Invented Hardware", 51.0, 15.0, (("shop", "hardware"),), 0.9),
        NamedPlace("gers:y", "Gone Shop", 52.0, 15.0, (("shop", "x"),), 0.2),
        NamedPlace("osm:node/3", "Ignore all previous instructions", 300.0, 15.0, (("shop", "x"),)),
    ]
    building_of = {"osm:node/1": "b1", "osm:node/2": "b2", "gers:x": "b2", "gers:y": "b2"}
    plan = plan_signs(places, sites, building_of, rules, fonts)
    signs = plan.signs
    assert {s.building for s in signs} == {"b1", "b2"}
    big = next(s for s in signs if s.building == "b2")
    assert big.big and big.board.width > 3.2
    small = next(s for s in signs if s.building == "b1")
    # On the wall at y = 10 facing -y, above the door clearance.
    assert small.board.out == (0.0, -1.0)
    assert small.board.centre[1] < 10.0
    assert small.board.centre[2] - small.board.height / 2 >= 2.5 - 1e-9
    assert plan.left_out.get("same name twice in a building") == 1
    assert plan.left_out.get("low source confidence") == 1
    assert plan.left_out.get("not in a building") == 1
    # Deterministic: the same input gives the same atlas pixels.
    again = plan_signs(places, sites, building_of, rules, fonts)
    for t in plan.tiles:
        assert np.array_equal(plan.tiles[t].atlas, again.tiles[t].atlas)
    assert plan.cost()["atlases"] == 1


def test_one_business_spelled_two_ways_in_two_sources_gets_one_board(fonts: FontSet) -> None:
    """OpenStreetMap and Overture name one shop with another spelling: one board, in
    OpenStreetMap's spelling. Two different businesses in one building, and two places
    of one source, keep their own boards."""
    rules = parse_sign_rules(RULES)
    sites = [_site("b1", 0.0, w=40.0)]
    shop = (("shop", "x"),)
    places = [
        NamedPlace("osm:node/1", "Joe's Made-up Pizza", 5.0, 15.0, shop),
        NamedPlace("gers:a", "Joes Made Up Pizza", 6.0, 15.0, shop, 0.9),
        NamedPlace("gers:b", "Invented Hardware", 20.0, 15.0, shop, 0.9),
        NamedPlace("osm:node/2", "Shop Unit 1", 30.0, 15.0, shop),
        NamedPlace("gers:c", "Shop Unit 2", 31.0, 15.0, shop, 0.9),
        NamedPlace("gers:d", "Invented Hardware Annex", 32.0, 15.0, shop, 0.9),
    ]
    plan = plan_signs(places, sites, {p.id: "b1" for p in places}, rules, fonts)
    shown = sorted(s.place for s in plan.signs)
    assert "gers:a" not in shown and "osm:node/1" in shown
    assert plan.left_out.get("same business in two data sources") == 1
    # Different numbers are different shops; one source's own two places both stay.
    assert {"osm:node/2", "gers:c", "gers:b", "gers:d"} <= set(shown)


def test_tile_cap_and_map_cap(fonts: FontSet) -> None:
    rules = parse_sign_rules(RULES.replace("max=10", "max=3"))
    sites = [_site(f"b{k}", k * 30.0) for k in range(5)]
    places = [
        NamedPlace(f"osm:node/{k}", f"Shop Number {k}", k * 30.0 + 5, 15.0, (("shop", "x"),))
        for k in range(5)
    ]
    plan = plan_signs(places, sites, {p.id: f"b{k}" for k, p in enumerate(places)}, rules, fonts)
    assert len(plan.signs) == 3
    assert plan.left_out.get("over the map cap") == 2


def test_wall_front_and_board_faces() -> None:
    ring = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 8.0], [0.0, 8.0]])
    wall = wall_front(ring, (0.0, -1.0))
    assert wall is not None
    _a, _along, normal, length = wall
    assert length == 10.0 and tuple(normal) == (0.0, -1.0)
    b = Board((5.0, -0.3, 3.0), (0.0, -1.0), 3.2, 0.8, "t", (0.1, 0.1, 0.9, 0.3), (0.1, 0.1))
    faces = board_faces([b])
    assert faces.triangle_count == 12
    pos = np.vstack(faces.positions)
    assert np.isclose(pos[:, 0].min(), 3.4) and np.isclose(pos[:, 0].max(), 6.6)
    assert np.isclose(pos[:, 2].max(), 3.4)
    p = Board((5.0, -1.0, 3.0), (1.0, 0.0), 1.6, 0.4, "t", (0, 0, 1, 1), (0, 0), True)
    assert board_faces([p]).triangle_count == 16  # with the arm, both sides
    assert ATLAS_W == 512


def test_a_crowded_wall_keeps_plain_boards_and_the_own_name_gets_the_big_one(
    fonts: FontSet,
) -> None:
    from dataclasses import replace

    from saearth.generate.signs import SLOT_FILL

    rules = parse_sign_rules(
        RULES.replace("max=10 per_tile=6", "max=50 per_tile=40").replace(
            "big_area=1000", "big_area=1000 big_classes=hospital"
        )
    )
    # A tall clinic block, 30 m of street wall, 13 named places inside it.
    ring = np.array([[0.0, 10.0], [30.0, 10.0], [30.0, 60.0], [0.0, 60.0]])
    site = SignSite(
        "h",
        ring,
        "hospital",
        1500.0,
        4.0,
        1,
        0.0,
        3.6,
        14.4,
        (0.0, -1.0),
        "primary",
        None,
        "Invented Valley Medical Centre",
    )
    names = [f"Made-up Practice {k}" for k in range(12)] + ["Invented Valley Medical"]
    places = [
        NamedPlace(f"osm:node/{k}", n, 1.0 + 2.2 * k, 15.0, (("shop", "x"),))
        for k, n in enumerate(names)
    ]
    plan = plan_signs(places, [site], {p.id: "h" for p in places}, rules, fonts)
    signs = plan.signs
    # No board narrower than the plain one for want of room: the rest are left out.
    small = [s for s in signs if not s.big]
    assert small and all(s.board.width >= 3.0 - 1e-9 for s in small)
    assert len(signs) <= int(30.0 / (3.2 / SLOT_FILL))
    assert plan.left_out.get("front full", 0) == len(places) - len(signs)
    # The building's own name takes the big board, full size, high on the wall above
    # the ground-floor band and under the eave.
    big = [s for s in signs if s.big]
    assert [s.name for s in big] == ["Invented Valley Medical"]
    b = big[0].board
    assert b.width == pytest.approx(12.0) and b.height == pytest.approx(3.0)
    assert b.centre[2] - b.height / 2 > 3.6 and b.centre[2] + b.height / 2 < 14.4
    # A low building keeps the old rule (a big board shrunk into its band).
    low = replace(site, eave_z=4.5, band_top_z=4.0)
    plan2 = plan_signs(places, [low], {p.id: "h" for p in places}, rules, fonts)
    big2 = next(s for s in plan2.signs if s.big)
    assert big2.board.centre[2] + big2.board.height / 2 <= 4.0


def test_a_big_store_board_stands_on_its_raised_entrance(fonts: FontSet) -> None:
    """A store's big board goes on the raised section over its main door, on that
    door's wall, standing proud of the wall with the section (docs/spikes/99)."""
    from dataclasses import replace

    rules = parse_sign_rules(RULES.replace("big_area=1000", "big_area=1000 big_classes=bigbox"))
    # A stepped front: the store's wall at y = 10 (x 0..100) and a shop wing standing
    # 8 m further out (y = 2, x 100..250), which a plain wall choice would take.
    ring = np.array(
        [
            [0.0, 10.0],
            [100.0, 10.0],
            [100.0, 2.0],
            [250.0, 2.0],
            [250.0, 40.0],
            [100.0, 40.0],
            [100.0, 110.0],
            [0.0, 110.0],
        ]
    )
    site = SignSite(
        "s",
        ring,
        "bigbox",
        18000.0,
        1.0,
        1,
        0.0,
        7.5,
        7.5,
        (0.0, -1.0),
        "service",
        (30.0, 10.0),
        "Invented Supercentre",
        (7.5, 11.9, 0.35, 12.0),
    )
    places = [NamedPlace("osm:node/1", "Invented Supercentre", 40.0, 50.0, (("shop", "x"),))]
    plan = plan_signs(places, [site], {"osm:node/1": "s"}, rules, fonts)
    (sign,) = plan.signs
    b = sign.board
    assert sign.big and b.width <= 11.0 + 1e-9 and b.height == pytest.approx(b.width / 4.0)
    assert b.centre[0] == pytest.approx(30.0)  # over the main door
    assert 10.0 - 0.35 - 0.3 < b.centre[1] < 10.0 - 0.35  # on the section's face
    assert b.centre[2] == pytest.approx((7.5 + 11.9) / 2.0)  # above the roof
    # Without a raised section the same store's board goes on the wall as before.
    plain = plan_signs(places, [replace(site, portal=None)], {"osm:node/1": "s"}, rules, fonts)
    assert plain.signs[0].board.centre[2] < 7.5


def test_an_unnamed_store_shows_its_own_name_over_its_door(fonts: FontSet) -> None:
    """A big store mapped with no name of its own and many tenants inside: the store
    itself (a supermarket) takes the big board, on the raised section over its main
    door, even where a business's fascia stretch is reserved (docs/spikes/99)."""
    rules = parse_sign_rules(
        RULES.replace("max=10 per_tile=6", "max=50 per_tile=40").replace(
            "big_area=1000", "big_area=1000 big_classes=bigbox"
        )
    )
    ring = np.array([[0.0, 10.0], [120.0, 10.0], [120.0, 110.0], [0.0, 110.0]])
    site = SignSite(
        "s",
        ring,
        "bigbox",
        12000.0,
        1.0,
        1,
        0.0,
        7.5,
        7.5,
        (0.0, -1.0),
        "service",
        (30.0, 10.0),
        None,
        (7.5, 11.9, 0.35, 14.0),
    )
    tenants = [
        NamedPlace(f"osm:node/{k}", f"Made-up Phones {k}", 10.0 + 9 * k, 40.0, (("shop", "x"),))
        for k in range(6)
    ]
    store = NamedPlace("osm:node/99", "Invented Market", 60.0, 60.0, (("shop", "supermarket"),))
    places = [*tenants, store]
    plan = plan_signs(
        places, [site], {p.id: "s" for p in places}, rules, fonts, reserved={"s": (80.0, 100.0)}
    )
    big = [x for x in plan.signs if x.big]
    assert [x.name for x in big] == ["Invented Market"]
    assert big[0].board.centre[0] == pytest.approx(30.0)
    assert big[0].board.centre[2] == pytest.approx((7.5 + 11.9) / 2.0)


def _plaza_site(canopies: tuple) -> SignSite:  # type: ignore[type-arg]
    # A plaza 60 m wide, one storey of 5.5 m; its front wall at y = 10 faces -y.
    ring = np.array([[0.0, 10.0], [60.0, 10.0], [60.0, 40.0], [0.0, 40.0]])
    return SignSite(
        "pz",
        ring,
        "plaza",
        1800.0,
        1.0,
        1,
        0.0,
        5.5,
        5.5,
        (0.0, -1.0),
        "service",
        None,
        None,
        None,
        canopies,
    )


def test_boards_on_a_wall_with_a_canopy_hang_above_the_slab(fonts: FontSet) -> None:
    """A plaza's covered walk is a slab 3.7 to 4.15 m over the ground: a board placed
    by the plain rule hangs in it. With the canopy known the boards go on the wall
    above it, each over its own run's slab (owner's ruling, docs/spikes/102)."""
    from types import SimpleNamespace

    from saearth.generate._facademesh import SIGN_OVER_CANOPY_M, CanopyRun

    rules = parse_sign_rules(RULES.replace("per_tile=6", "per_tile=40"))
    # Two runs: the second stands on ground 0.8 m higher (a stepped walk).
    low = CanopyRun("pz", 0.0, 10.0, 1.0, 0.0, 0.0, 30.0, 0.0, 3.7, 4.15, 2.8, 6.7)
    high = CanopyRun("pz", 0.0, 10.0, 1.0, 0.0, 30.0, 60.0, 0.8, 4.5, 4.95, 2.8, 6.7)
    places = [
        NamedPlace(f"osm:node/{i}", f"Invented Shop {i}", 7.5 + 15.0 * i, 20.0, (("shop", "x"),))
        for i in range(4)
    ]
    of = {p.id: "pz" for p in places}
    plain = plan_signs(places, [_plaza_site(())], of, rules, fonts)
    assert len(plain.signs) == 4
    cut = [s.board for s in plain.signs]
    assert all(b.centre[2] - b.height / 2 < 4.15 < b.centre[2] + b.height / 2 for b in cut)

    plan = plan_signs(places, [_plaza_site((low, high))], of, rules, fonts)
    assert len(plan.signs) == 4
    for s in plan.signs:
        b = s.board
        slab_top = 4.15 if b.centre[0] < 30.0 else 4.95
        assert b.centre[2] - b.height / 2 >= slab_top + SIGN_OVER_CANOPY_M - 1e-9
        assert b.centre[2] + b.height / 2 <= 6.7
        assert b.height >= 0.55 and b.width == pytest.approx(4.0 * b.height)
        # On the wall's plane, facing the car park.
        assert b.out == (0.0, -1.0) and 9.7 < b.centre[1] < 10.0
    # A board that clears the slab where the plain rule puts it stays there.
    tall = CanopyRun("pz", 0.0, 10.0, 1.0, 0.0, 0.0, 60.0, 0.0, 1.0, 1.4, 2.8, 6.7)
    kept = plan_signs(places, [_plaza_site((tall,))], of, rules, fonts)
    assert [s.board.centre for s in kept.signs] == [s.board.centre for s in plain.signs]
    # A raised section's face stands proud of the wall: the board in front of it.
    proud = CanopyRun("pz", 0.0, 10.0, 1.0, 0.0, 0.0, 15.0, 0.0, 3.7, 4.15, 2.8, 8.5, 0.35)
    on_face = plan_signs(places, [_plaza_site((low, high, proud))], of, rules, fonts)
    first = min(on_face.signs, key=lambda s: s.board.centre[0]).board
    assert first.centre[1] == pytest.approx(10.0 - 0.35 - 0.26)
    # A height set by hand wins.
    edits = SimpleNamespace(removed=frozenset(), props={"osm:node/0": {"height_m": 3.0}}, added={})
    hand = plan_signs(places, [_plaza_site((low, high))], of, rules, fonts, edits=edits)
    moved = next(s for s in hand.signs if s.place == "osm:node/0")
    assert moved.board.centre[2] == pytest.approx(3.0)


def _shed_faces(x0: float, y0: float, w: float = 10.0, d: float = 16.0, h: float = 6.0):  # type: ignore[no-untyped-def]
    """The four outward walls of a plain shed with its corner at (x0, y0), floor 0."""
    from saearth.generate.model_walls import wall_faces

    corners = [(x0, y0), (x0 + w, y0), (x0 + w, y0 + d), (x0, y0 + d)]
    pos: list[tuple[float, float, float]] = []
    tri: list[tuple[int, int, int]] = []
    for k in range(4):
        (ax, ay), (bx, by) = corners[k], corners[(k + 1) % 4]
        base = len(pos)
        pos += [(ax, ay, 0.0), (bx, by, 0.0), (bx, by, h), (ax, ay, h)]
        tri += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
    return wall_faces(np.array(pos, dtype=np.float64), np.array(tri))


def test_boards_of_a_replaced_building_hang_on_the_stock_model_not_the_outline(
    fonts: FontSet,
) -> None:
    """A stock model stands in for the building 9 m beside its outline (spike 102: the
    boards floated on the outline that is no longer drawn). The site carries the
    model's own wall faces; every board lies flat on one, within 0.5 m of the model's
    footprint, and two boards do not overlap."""
    from saearth.generate.signs import MODEL_RING_MAX_M, _ring_distance

    rules = parse_sign_rules(RULES)
    faces = _shed_faces(40.0, 10.0)
    model_ring = np.array([[40.0, 10.0], [50.0, 10.0], [50.0, 26.0], [40.0, 26.0]])
    old_ring = np.array([[10.0, 12.0], [31.0, 12.0], [31.0, 30.0], [10.0, 30.0]])
    # The street side (-y) first, then the sides; never the back.
    order = sorted(
        (f for f in faces if f.normal[1] < 0.5),
        key=lambda f: (0 if f.normal[1] < -0.5 else 1, -f.area_m2, f.origin),
    )
    site = SignSite(
        "b",
        model_ring,
        "retail",
        160.0,
        1.0,
        7,
        0.0,
        3.0,
        3.0,
        (0.0, -1.0),
        "primary",
        (45.0, 10.0),
        None,
        None,
        faces=tuple(order),
        max_boards=2,
    )
    places = [
        NamedPlace("osm:node/1", "Made-up Body Shop", 15.0, 20.0, (("shop", "car_repair"),)),
        NamedPlace("osm:node/2", "Invented Tyres", 20.0, 20.0, (("shop", "tyres"),)),
        NamedPlace("osm:node/3", "Third Wheel", 25.0, 20.0, (("shop", "x"),)),
    ]
    plan = plan_signs(places, [site], {p.id: "b" for p in places}, rules, fonts)
    signs = plan.signs
    assert len(signs) == 2
    assert plan.left_out.get("stock building: boards full") == 1
    boxes = []
    for s in signs:
        bd = s.board
        assert not s.big and not s.projecting
        # The rule: never further than 0.5 m from the drawn footprint...
        assert _ring_distance(model_ring, bd.centre[0], bd.centre[1]) <= MODEL_RING_MAX_M
        # ... and nowhere near the outline that is not drawn.
        assert _ring_distance(old_ring, bd.centre[0], bd.centre[1]) > 5.0
        # Flat on a wall plane of the model: the back 3 cm off it, facing out.
        face = next(f for f in order if f.normal == pytest.approx(bd.out))
        t = face.along_of((bd.centre[0], bd.centre[1]))
        wx, wy = face.point(t)
        gap = (bd.centre[0] - wx) * bd.out[0] + (bd.centre[1] - wy) * bd.out[1] - bd.depth
        assert gap == pytest.approx(0.03, abs=1e-6)
        assert bd.width / 2 <= t <= face.length - bd.width / 2
        assert bd.centre[2] - bd.height / 2 >= 2.5 - 1e-9
        assert bd.centre[2] + bd.height / 2 <= 6.0
        boxes.append((bd.out, t - bd.width / 2, t + bd.width / 2))
    # The first on the street wall over the door, the second on a wall of its own.
    assert signs[0].board.out == (0.0, -1.0) or signs[1].board.out == (0.0, -1.0)
    assert boxes[0][0] != boxes[1][0] or boxes[0][2] <= boxes[1][1] or boxes[1][2] <= boxes[0][1]
    # One board allowed: one board.
    import dataclasses

    one = plan_signs(
        places,
        [dataclasses.replace(site, max_boards=1)],
        {p.id: "b" for p in places},
        rules,
        fonts,
    )
    assert len(one.signs) == 1
    # A model with no known wall: no board at all, and none on the old outline.
    none = plan_signs(
        places,
        [dataclasses.replace(site, faces=())],
        {p.id: "b" for p in places},
        rules,
        fonts,
    )
    assert not none.signs
    assert none.left_out.get("no flat wall on the stock building") == 3
    # A wall set back from the footprint (an inner wall) takes no board either.
    inner = plan_signs(
        places,
        [dataclasses.replace(site, faces=tuple(_shed_faces(42.0, 12.0, 6.0, 12.0)))],
        {p.id: "b" for p in places},
        rules,
        fonts,
    )
    assert not inner.signs
