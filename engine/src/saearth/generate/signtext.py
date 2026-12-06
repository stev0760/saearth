"""Text for the stock road-sign effect: what the game's sign font can show, and the
rotation that turns the game's text quad to face a direction
(docs/spikes/35-road-signs-and-names.md; docs/research/stock-model-effects.md).

The font (``roadsignfont`` in the stock ``particle.txd``) is single-byte Latin with 86
mapped characters plus ``_`` for a space (``twodfx.SIGN_CHARS``). Text from the map
data is data (rule 10): it is cleaned, tested against that set and either passed on
unchanged apart from spaces and the region's abbreviations, or refused with a reason
(the caller then bakes it into a generated board with the project's own renderer).
Accents are never stripped: a name the font cannot spell goes to the renderer.
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Callable, Mapping, Sequence

from saearth.text.shape import clean_name
from saearth.writers.twodfx import SIGN_CHARS, SIGN_LINE_CHARS, SIGN_LINES


def abbreviate(text: str, table: Mapping[str, str]) -> str:
    """Whole words replaced by the region's short forms (``roadsign abbreviate``)."""
    return " ".join(table.get(w, w) for w in text.split(" "))


def stock_line(
    text: str | None, table: Mapping[str, str] = {}, width: int = SIGN_LINE_CHARS
) -> tuple[str | None, str | None]:
    """(the line as the sign effect stores it, None) or (None, why not). Spaces become
    ``_``; a line that is too long is abbreviated by the region's table first."""
    t = clean_name(text)
    if t is None:
        return None, "empty"
    if any(ord(c) > 127 for c in t):
        return None, "letters the stock sign font lacks"
    if len(t) > width:
        t = abbreviate(t, table)
    if len(t) > width:
        return None, f"longer than {width} characters"
    line = t.replace(" ", "_")
    bad = sorted(set(line) - SIGN_CHARS)
    if bad:
        return None, "characters the stock sign font lacks (" + "".join(bad) + ")"
    return line, None


def centred(line: str, width: int = SIGN_LINE_CHARS) -> str:
    """``line`` padded with ``_`` (the blank) on the left so it reads centred."""
    return "_" * ((width - len(line)) // 2) + line


def stock_lines(
    texts: Sequence[str], table: Mapping[str, str] = {}
) -> tuple[tuple[str, ...] | None, str | None]:
    """Up to four sign lines, or (None, the first reason one line failed)."""
    if not texts:
        return None, "no text"
    if len(texts) > SIGN_LINES:
        return None, f"more than {SIGN_LINES} lines"
    out = []
    for t in texts:
        line, why = stock_line(t, table)
        if line is None:
            return None, why
        out.append(centred(line))
    return tuple(out), None


def sign_rotation(ux: float, uy: float) -> tuple[float, float, float]:
    """(rx, ry, rz) degrees for a road-sign effect whose text faces the horizontal unit
    direction (ux, uy), upright and reading left to right for a viewer looking back
    along it.

    The game builds the text in its local x-y plane facing +z (x along the line, y up
    the lines) and turns it about z (replacing), then x, then y (each after the last,
    world axes: ``CEntity::CreateEffects`` in gta-reversed, read). With rz = -90 and
    ry = -90 the local x goes to the viewer's right and y to world up, and rx turns the
    face about the vertical: rx = atan2(-uy, -ux). The stock rotation (0, -90, -90) is
    this form (a face towards -x)."""
    return (math.degrees(math.atan2(-uy, -ux)), -90.0, -90.0)


def _rot(axis: str, deg: float) -> list[list[float]]:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    if axis == "x":
        return [[1, 0, 0], [0, c, -s], [0, s, c]]
    if axis == "y":
        return [[c, 0, s], [0, 1, 0], [-s, 0, c]]
    return [[c, -s, 0], [s, c, 0], [0, 0, 1]]


def apply_game_rotation(
    rotation: tuple[float, float, float], v: tuple[float, float, float]
) -> tuple[float, float, float]:
    """A local vector of the text quad turned as the game turns it: z, then x, then y."""
    rx, ry, rz = rotation
    out = list(v)
    for axis, deg in (("z", rz), ("x", rx), ("y", ry)):
        m = _rot(axis, deg)
        out = [sum(m[i][j] * out[j] for j in range(3)) for i in range(3)]
    return (out[0], out[1], out[2])


# --------------------------------------------------------------------------------------
# Names in a script no bundled font covers (the owner's rule of 2026-11-27)
# --------------------------------------------------------------------------------------
#
# A sign or shop front shows the name as mapped when every letter of it can be drawn.
# Otherwise, from the map data in this order: name:en, int_name, then a name:<lang> tag
# in Latin script (a ``-Latn`` key first, then any whose value is Latin), then a built-in
# romanization for the few scripts that have a simple deterministic one (Hangul, kana,
# Georgian, Greek); otherwise no text (the caller leaves the sign off and counts it). No
# new dependency; tables written here from the published schemes (Revised Romanization
# of Korean, Hepburn, the Georgian national system of 2002, ELOT 743, the Greek
# standard of the Latin names on Greek road signs).


def _letters(text: str) -> list[str]:
    return [c for c in text if unicodedata.category(c)[0] in ("L", "M")]


def is_latin(text: str) -> bool:
    """Every letter of ``text`` is a Latin letter (accents allowed)."""
    letters = _letters(text)
    return bool(letters) and all(
        unicodedata.category(c)[0] == "M" or "LATIN" in unicodedata.name(c, "") for c in letters
    )


_L = (
    "g",
    "kk",
    "n",
    "d",
    "tt",
    "r",
    "m",
    "b",
    "pp",
    "s",
    "ss",
    "",
    "j",
    "jj",
    "ch",
    "k",
    "t",
    "p",
    "h",
)
_V = (
    "a",
    "ae",
    "ya",
    "yae",
    "eo",
    "e",
    "yeo",
    "ye",
    "o",
    "wa",
    "wae",
    "oe",
    "yo",
    "u",
    "wo",
    "we",
    "wi",
    "yu",
    "eu",
    "ui",
    "i",
)
_T = (
    "",
    "k",
    "k",
    "k",
    "n",
    "n",
    "n",
    "t",
    "l",
    "k",
    "m",
    "l",
    "l",
    "l",
    "p",
    "l",
    "m",
    "p",
    "p",
    "t",
    "t",
    "ng",
    "t",
    "t",
    "k",
    "t",
    "p",
    "t",
)

_KANA = {
    "あ": "a",
    "い": "i",
    "う": "u",
    "え": "e",
    "お": "o",
    "か": "ka",
    "き": "ki",
    "く": "ku",
    "け": "ke",
    "こ": "ko",
    "が": "ga",
    "ぎ": "gi",
    "ぐ": "gu",
    "げ": "ge",
    "ご": "go",
    "さ": "sa",
    "し": "shi",
    "す": "su",
    "せ": "se",
    "そ": "so",
    "ざ": "za",
    "じ": "ji",
    "ず": "zu",
    "ぜ": "ze",
    "ぞ": "zo",
    "た": "ta",
    "ち": "chi",
    "つ": "tsu",
    "て": "te",
    "と": "to",
    "だ": "da",
    "ぢ": "ji",
    "づ": "zu",
    "で": "de",
    "ど": "do",
    "な": "na",
    "に": "ni",
    "ぬ": "nu",
    "ね": "ne",
    "の": "no",
    "は": "ha",
    "ひ": "hi",
    "ふ": "fu",
    "へ": "he",
    "ほ": "ho",
    "ば": "ba",
    "び": "bi",
    "ぶ": "bu",
    "べ": "be",
    "ぼ": "bo",
    "ぱ": "pa",
    "ぴ": "pi",
    "ぷ": "pu",
    "ぺ": "pe",
    "ぽ": "po",
    "ま": "ma",
    "み": "mi",
    "む": "mu",
    "め": "me",
    "も": "mo",
    "や": "ya",
    "ゆ": "yu",
    "よ": "yo",
    "ら": "ra",
    "り": "ri",
    "る": "ru",
    "れ": "re",
    "ろ": "ro",
    "わ": "wa",
    "を": "o",
    "ん": "n",
    "ゔ": "vu",
}
_SMALL_Y = {"ゃ": "a", "ゅ": "u", "ょ": "o"}
_GEORGIAN = dict(
    zip(
        "აბგდევზთიკლმნოპჟრსტუფქღყშჩცძწჭხჯჰ",
        [
            "a",
            "b",
            "g",
            "d",
            "e",
            "v",
            "z",
            "t",
            "i",
            "k'",
            "l",
            "m",
            "n",
            "o",
            "p'",
            "zh",
            "r",
            "s",
            "t'",
            "u",
            "p",
            "k",
            "gh",
            "q'",
            "sh",
            "ch",
            "ts",
            "dz",
            "ts'",
            "ch'",
            "kh",
            "j",
            "h",
        ],
        strict=True,
    )
)


def _hangul(c: str) -> str | None:
    s = ord(c) - 0xAC00
    if not 0 <= s < 11172:
        return None
    return _L[s // 588] + _V[(s % 588) // 28] + _T[s % 28]


def _kana_word(word: str) -> str | None:
    out: list[str] = []
    double = False
    for c in word:
        h = chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c
        if h in ("っ",):
            double = True
            continue
        if c == "ー":
            continue
        if h in _SMALL_Y and out and out[-1].endswith("i"):
            prev = out.pop()
            stem = prev[:-1] if prev[:-1] in ("sh", "ch", "j") else prev[:-1] + "y"
            out.append(stem + _SMALL_Y[h])
            continue
        r = _KANA.get(h)
        if r is None:
            return None
        if double:
            r = ("t" if r.startswith("ch") else r[0]) + r
            double = False
        out.append(r)
    return "".join(out)


# ELOT 743 (the Greek standard; the Latin names on Greek road signs). Letters, then the
# letter pairs read as one sound (a diaeresis on the second letter parts them).
_GREEK_LETTERS = (
    "α=a β=v γ=g δ=d ε=e ζ=z η=i θ=th ι=i κ=k λ=l μ=m ν=n ξ=x ο=o π=p ρ=r σ=s ς=s "  # noqa: RUF001
    "τ=t υ=y φ=f χ=ch ψ=ps ω=o"  # noqa: RUF001
)
_GREEK_PAIR_TABLE = "ου=ou αι=ai ει=ei οι=oi υι=yi γγ=ng γκ=gk γξ=nx γχ=nch μπ=mp ντ=nt"  # noqa: RUF001
_GREEK = dict(pair.split("=") for pair in _GREEK_LETTERS.split())
_GREEK_PAIRS = dict(pair.split("=") for pair in _GREEK_PAIR_TABLE.split())
_UPSILON = "υ"  # noqa: RUF001
_GREEK_U = {"α": "a", "ε": "e", "η": "i"}  # noqa: RUF001
"""Alpha, epsilon or eta with upsilon: v before a vowel or a voiced consonant, f before a
voiceless one and at a word's end."""
_GREEK_VOICED = set("αεηιουωβγδζλμνρ")


def _is_greek(c: str) -> bool:
    return "GREEK" in unicodedata.name(c, "")


def _greek_word(word: str) -> str | None:
    """A run of Greek letters (accents allowed) in ELOT 743, lower case; None when a
    letter is not in the table."""
    base: list[str] = []
    apart: list[bool] = []
    for c in word:
        parts = unicodedata.normalize("NFD", c.lower())
        if parts[0] not in _GREEK:
            return None
        base.append(parts[0])
        apart.append("̈" in parts[1:])
    out: list[str] = []
    i = 0
    while i < len(base):
        c = base[i]
        nxt = base[i + 1] if i + 1 < len(base) else ""
        joined = bool(nxt) and not apart[i + 1]
        if joined and c in _GREEK_U and nxt == _UPSILON:
            after = base[i + 2] if i + 2 < len(base) else ""
            out.append(_GREEK_U[c] + ("v" if after in _GREEK_VOICED else "f"))
            i += 2
        elif joined and (c + nxt) in _GREEK_PAIRS:
            out.append(_GREEK_PAIRS[c + nxt])
            i += 2
        else:
            out.append(_GREEK[c])
            i += 1
    return "".join(out)


def romanize(text: str) -> str | None:
    """A Latin spelling of ``text`` when every letter is Hangul, kana, Georgian or Greek
    (or already Latin, or a digit); None for anything else (Han characters among them).
    Each word capitalised. Deterministic."""
    words = []
    for word in text.split(" "):
        if not word:
            continue
        parts: list[str] = []
        run = ""
        greek = ""
        for c in [*word, " "]:
            if "ぁ" <= c <= "ヿ":
                run += c
                continue
            if unicodedata.category(c).startswith("L") and _is_greek(c):
                greek += c
                continue
            if run:
                k = _kana_word(run)
                if k is None:
                    return None
                parts.append(k)
                run = ""
            if greek:
                g = _greek_word(greek)
                if g is None:
                    return None
                parts.append(g)
                greek = ""
            if c == " ":
                break
            if c in _GEORGIAN:
                parts.append(_GEORGIAN[c])
            elif (h := _hangul(c)) is not None:
                parts.append(h)
            elif not unicodedata.category(c).startswith("L") or is_latin(c):
                parts.append(c)
            else:
                return None
        w = "".join(parts)
        words.append(w[:1].upper() + w[1:])
    out = " ".join(words)
    return out or None


def sign_name(
    name: str | None, tags: Mapping[str, str], can_draw: Callable[[str], bool]
) -> tuple[str | None, str]:
    """(the text a sign shows, where it came from): ``name`` if every letter can be
    drawn, else ``name:en``, ``int_name``, a Latin ``name:<lang>``, a romanization, or
    (None, "no font for the script"). Tag values are data (rule 10), cleaned here."""
    first = clean_name(name)
    if first is not None and can_draw(first):
        return first, "name"
    if first is None:
        return None, "no name"
    for key in ("name:en", "int_name"):
        alt = clean_name(tags.get(key))
        if alt is not None and is_latin(alt) and can_draw(alt):
            return alt, key
    langs = sorted(k for k in tags if k.startswith("name:") and k != "name:en")
    for key in sorted(langs, key=lambda k: (not k.endswith("-Latn"), k)):
        alt = clean_name(tags.get(key))
        if alt is not None and is_latin(alt) and can_draw(alt):
            return alt, key
    rom = romanize(first)
    if rom is not None and can_draw(rom):
        return rom, "romanized"
    return None, "no font for the script"


def font_can_draw(fonts) -> Callable[[str], bool]:  # type: ignore[no-untyped-def]
    """``can_draw`` for a font set: every letter and digit has a glyph in some font."""

    def can(text: str) -> bool:
        return all(
            fonts.font_for(ord(c)) is not None
            for c in text
            if unicodedata.category(c)[0] in ("L", "M", "N")
        )

    return can
