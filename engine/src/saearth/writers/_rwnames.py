"""Name rules shared by the binary writers."""

from __future__ import annotations

import re

# An IMG directory entry holds 24 bytes: 23 characters and a terminating NUL. The
# model's file name is "<model_name>.dff" (or .col / .txd), so a model name may have
# at most 23 - 4 = 19 characters. The character set is kept to what IDE/IPL text
# lines and every IMG tool handle without quoting.
MODEL_NAME_MAX = 19
TEXTURE_NAME_MAX = 31  # TXD native texture names are 32-byte NUL-padded fields
_NAME_RE = re.compile(r"[A-Za-z0-9_]+")


def check_model_name(name: str) -> str:
    if not 1 <= len(name) <= MODEL_NAME_MAX or not _NAME_RE.fullmatch(name):
        raise ValueError(
            f"model name {name!r} must be 1..{MODEL_NAME_MAX} characters of A-Z, a-z, 0-9, _"
        )
    return name


def check_texture_name(name: str) -> str:
    if not 1 <= len(name) <= TEXTURE_NAME_MAX or not _NAME_RE.fullmatch(name):
        raise ValueError(
            f"texture name {name!r} must be 1..{TEXTURE_NAME_MAX} characters of A-Z, a-z, 0-9, _"
        )
    return name
