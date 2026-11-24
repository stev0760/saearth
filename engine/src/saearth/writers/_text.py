"""Shared helpers for the San Andreas text-format writers (IDE, IPL, gta.dat, water.dat).

Private to the ``writers`` package. Everything here is about being strict on write and
deterministic: fixed number formatting, LF line endings, ASCII output, no timestamps.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

#: Longest model or TXD name the game can take. The stock IMG directory stores names in
#: a 24-byte field including the NUL, and the entry is "<name>.dff" or "<name>.txd", so
#: 23 - 4 = 19 characters remain for the name. The longest name in the stock .ide files
#: is exactly 19 characters (checked read-only against a local install).
MAX_NAME_LEN = 19

#: Model info ids are 0..19999 in the original game (20000-entry model info array).
MAX_MODEL_ID = 19999

_NAME_RE = re.compile(r"[A-Za-z0-9_\-]+")
_TOKEN_RE = re.compile(r'"[^"]*"|[^\s,]+')


class TextFormatError(ValueError):
    """Raised for invalid values on write and for malformed lines on parse."""


def fmt_float(value: float, places: int) -> str:
    """Fixed-point text with trailing zeros stripped and no negative zero.

    Deterministic across platforms (no repr/exponent forms). The caller picks ``places``
    per field; see the constants in each module for the justification.
    """
    if not math.isfinite(value):
        raise TextFormatError(f"value is not finite: {value!r}")
    text = f"{value:.{places}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in ("-0", ""):
        text = "0"
    return text


def fmt_fixed(value: float, places: int) -> str:
    """Fixed-point text with exactly ``places`` decimals (no stripping), no negative zero."""
    if not math.isfinite(value):
        raise TextFormatError(f"value is not finite: {value!r}")
    text = f"{value:.{places}f}"
    if float(text) == 0.0:
        text = f"{0.0:.{places}f}"
    return text


def check_name(label: str, name: str, max_len: int = MAX_NAME_LEN) -> None:
    """Reject empty, too long, or separator/whitespace containing names."""
    if not name:
        raise TextFormatError(f"{label} is empty")
    if len(name) > max_len:
        raise TextFormatError(f"{label} {name!r} is {len(name)} characters, the limit is {max_len}")
    if not _NAME_RE.fullmatch(name):
        raise TextFormatError(
            f"{label} {name!r} may only contain letters, digits, '_' and '-' "
            "(no whitespace, commas, quotes, dots or path separators)"
        )


def check_int_range(label: str, value: int, low: int, high: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TextFormatError(f"{label} must be an int, got {value!r}")
    if not low <= value <= high:
        raise TextFormatError(f"{label} {value} is out of range {low}..{high}")


def check_finite(label: str, value: float) -> None:
    if not math.isfinite(value):
        raise TextFormatError(f"{label} is not finite: {value!r}")


def read_source(text_or_path: str | Path) -> str:
    """A ``Path`` is read from disk, a ``str`` is taken as the text itself."""
    if isinstance(text_or_path, Path):
        return text_or_path.read_bytes().decode("latin-1")
    return text_or_path


def write_source(path: Path, text: str) -> None:
    """Write ASCII text with LF endings exactly as given."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("ascii"))


def clean_lines(text: str) -> list[tuple[int, str]]:
    """(1-based line number, stripped line) with comments and blank lines removed."""
    out: list[tuple[int, str]] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if line:
            out.append((number, line))
    return out


def tokens(line: str) -> list[str]:
    """Split on commas and/or whitespace, keeping "quoted names" as one token."""
    return _TOKEN_RE.findall(line)


def to_int(token: str, line_no: int) -> int:
    try:
        return int(token)
    except ValueError:
        try:
            as_float = float(token)
        except ValueError:
            raise TextFormatError(f"line {line_no}: expected an integer, got {token!r}") from None
        if as_float != int(as_float):
            raise TextFormatError(f"line {line_no}: expected an integer, got {token!r}") from None
        return int(as_float)


def to_float(token: str, line_no: int) -> float:
    try:
        return float(token)
    except ValueError:
        raise TextFormatError(f"line {line_no}: expected a number, got {token!r}") from None
