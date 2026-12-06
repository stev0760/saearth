"""Names in a script no bundled font covers: the anglicized fallback (spike 40,
owner's rule of 2026-11-27). Invented names only."""

from __future__ import annotations

from saearth.generate.signtext import font_can_draw, is_latin, romanize, sign_name


def latin_only(text: str) -> bool:
    """A stand-in font set that draws Latin and digits only."""
    return all(is_latin(c) or not c.isalpha() for c in text)


def test_drawable_name_is_kept() -> None:
    assert sign_name("Quill Bakery", {"name:en": "Other"}, latin_only) == ("Quill Bakery", "name")


def test_order_of_preference() -> None:
    tags = {
        "name:en": "Lantern Tea House",
        "int_name": "Lantern Teahouse",
        "name:ja-Latn": "Chochin Chaya",
    }
    assert sign_name("提灯茶屋", tags, latin_only) == ("Lantern Tea House", "name:en")
    del tags["name:en"]
    assert sign_name("提灯茶屋", tags, latin_only) == ("Lantern Teahouse", "int_name")
    del tags["int_name"]
    assert sign_name("提灯茶屋", tags, latin_only) == ("Chochin Chaya", "name:ja-Latn")
    # A Latin-script name:<lang> without the -Latn key counts; a non-Latin one does not.
    assert sign_name("提灯茶屋", {"name:zh": "提灯", "name:fr": "Lanterne"}, latin_only) == (
        "Lanterne",
        "name:fr",
    )


def test_romanized_when_simple_else_off() -> None:
    assert sign_name("한빛", {}, latin_only) == ("Hanbit", "romanized")
    assert sign_name("さくら", {}, latin_only) == ("Sakura", "romanized")
    assert sign_name("キッチン", {}, latin_only) == ("Kitchin", "romanized")
    assert sign_name("თბილისი", {}, latin_only) == ("Tbilisi", "romanized")
    # Han characters have no simple romanization: no sign.
    assert sign_name("提灯茶屋", {}, latin_only) == (None, "no font for the script")


def test_romanize_mixed_and_deterministic() -> None:
    assert romanize("한빛 7") == "Hanbit 7"
    assert romanize("しょうゆ") == "Shouyu"
    assert romanize("提灯") is None
    assert romanize("한빛") == romanize("한빛")


def test_font_can_draw_with_the_bundled_fonts() -> None:
    from saearth.text import load_font_set

    can = font_can_draw(load_font_set())
    assert can("Quill Lane") and can("गली")  # Latin and Devanagari are bundled
    assert not can("提灯")


def test_romanize_greek_in_elot_743() -> None:
    # The Latin names on Greek road signs: v or f for upsilon after alpha, epsilon or eta
    # by the next letter, the letter pairs read as one sound, a diaeresis parts a pair.
    for greek, latin in (
        ("Γεωργίτσι", "Georgitsi"),
        ("Καστόρειο", "Kastoreio"),
        ("Ναύπλιο", "Nafplio"),
        ("Ευρώπη", "Evropi"),
        ("Αλευρού", "Alevrou"),
        ("Θεσσαλονίκη", "Thessaloniki"),
        ("Άγγελος", "Angelos"),
        ("Λογκανίκος", "Logkanikos"),
        ("Χαΐδάρι", "Chaidari"),
        ("Άγιος Κωνσταντίνος", "Agios Konstantinos"),
        ("ΣΠΑΡΤΗ", "Sparti"),
    ):
        assert romanize(greek) == latin, greek
    assert sign_name("Περιβόλια", {}, latin_only) == ("Perivolia", "romanized")
