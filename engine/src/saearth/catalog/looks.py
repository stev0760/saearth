"""Stock textures for ground and road looks, taken from the user's own install.

``data/textures/stock-looks.txt`` (names only, rule 1) says which stock texture each
look uses, from which TXD and at what repeat size. ``gather_textures`` reads those
textures from ``models/gta3.img`` of the user's install (read only) and returns them
in stored form, ready to be copied into a map's own TXD in the build folder. Nothing
from the game is written anywhere else.
"""

from __future__ import annotations

import os
import shlex
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from saearth.catalog.sources import ImgArchive
from saearth.catalog.txdread import TxdError, read_txd
from saearth.writers.txd import EncodedTexture

ENV_TEXTURES_DIR = "SAEARTH_TEXTURES_DIR"
LOOKS_FILE = "stock-looks.txt"


class LookTableError(ValueError):
    pass


@dataclass(frozen=True)
class StockLook:
    look: str
    texture: str
    txd: str
    metres: float
    tint: tuple[float, float, float] | None = None
    """Colour the look should read as on average (``tint=r,g,b``); the texture's own
    mean colour when absent."""
    height: float | None = None
    """Height in metres of one repeat (walls) or of the piece (windows, doors) when it
    is not ``metres`` (``height=``); None means square."""
    glass: tuple[float, float, float, float] | None = None
    """The main glass pane of a window or shopfront piece (``glass=x0,y0,x1,y1``):
    fractions of the texture's width and height, rows from the top. Lit panes at night
    are drawn over it (``saearth.generate.nightlook``); None: no pane known."""
    glasses: tuple[tuple[float, float, float, float], ...] = ()
    """Every glass pane of the texture (``glass=`` rectangles separated by ``/``: a wall
    sheet with two windows has two); ``glass`` is the first."""

    @property
    def height_m(self) -> float:
        return self.height if self.height is not None else self.metres


def default_looks_path() -> Path | None:
    """``SAEARTH_TEXTURES_DIR/stock-looks.txt`` if set, else ``data/textures`` of the
    source checkout."""
    env = os.environ.get(ENV_TEXTURES_DIR)
    if env:
        return Path(env) / LOOKS_FILE
    repo = Path(__file__).resolve().parents[4] / "data" / "textures" / LOOKS_FILE
    return repo if repo.is_file() else None


def parse_look_table(text: str, where: str = "stock-looks") -> dict[str, StockLook]:
    out: dict[str, StockLook] = {}
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        fields = shlex.split(line)
        look, rest = fields[0], fields[1:]
        values: dict[str, str] = {}
        for item in rest:
            key, sep, value = item.partition("=")
            if not sep or key not in ("texture", "txd", "metres", "tint", "height", "glass"):
                raise LookTableError(f"{where}:{number}: bad field {item!r}")
            values[key] = value
        if not {"texture", "txd", "metres"} <= set(values):
            raise LookTableError(f"{where}:{number}: needs texture=, txd= and metres=")
        try:
            metres = float(values["metres"])
        except ValueError as err:
            raise LookTableError(f"{where}:{number}: metres must be a number") from err
        if metres <= 0:
            raise LookTableError(f"{where}:{number}: metres must be positive")
        if look in out:
            raise LookTableError(f"{where}:{number}: look {look!r} listed twice")
        tint = None
        if "tint" in values:
            parts = values["tint"].split(",")
            try:
                rgb = tuple(float(v) for v in parts)
            except ValueError as err:
                raise LookTableError(f"{where}:{number}: tint must be r,g,b") from err
            if len(rgb) != 3 or not all(0 <= v <= 255 for v in rgb):
                raise LookTableError(f"{where}:{number}: tint must be r,g,b in 0..255")
            tint = (rgb[0], rgb[1], rgb[2])
        height = None
        if "height" in values:
            try:
                height = float(values["height"])
            except ValueError as err:
                raise LookTableError(f"{where}:{number}: height must be a number") from err
            if not height > 0:
                raise LookTableError(f"{where}:{number}: height must be positive")
        glasses: list[tuple[float, float, float, float]] = []
        for part in values["glass"].split("/") if "glass" in values else ():
            try:
                g = tuple(float(v) for v in part.split(","))
            except ValueError as err:
                raise LookTableError(f"{where}:{number}: glass must be x0,y0,x1,y1") from err
            if len(g) != 4 or not (0 <= g[0] < g[2] <= 1 and 0 <= g[1] < g[3] <= 1):
                raise LookTableError(
                    f"{where}:{number}: glass must be x0,y0,x1,y1 fractions, x0 < x1, y0 < y1"
                )
            glasses.append((g[0], g[1], g[2], g[3]))
        out[look] = StockLook(
            look,
            values["texture"],
            values["txd"].removesuffix(".txd"),
            metres,
            tint,
            height,
            glasses[0] if glasses else None,
            tuple(glasses),
        )
    return out


def load_look_table(path: Path | None = None) -> dict[str, StockLook]:
    path = path or default_looks_path()
    if path is None:
        raise LookTableError("no stock-looks.txt found (set SAEARTH_TEXTURES_DIR)")
    return parse_look_table(path.read_text(encoding="utf-8"), path.name)


def gather_textures(
    install: Path, looks: Mapping[str, StockLook], wanted: Iterable[str] | None = None
) -> tuple[dict[str, EncodedTexture], list[str]]:
    """The stock texture of each wanted look, read from the install's gta3.img.

    Looks for the named TXD first, then any TXD holding a texture of that name (the
    largest one). Returns (textures by look, problems); a look whose texture is not
    found is left out and named in the problems.
    """
    names = sorted(looks if wanted is None else set(wanted))
    out: dict[str, EncodedTexture] = {}
    problems: list[str] = []
    cache: dict[str, list[EncodedTexture] | None] = {}
    with ImgArchive(install / "models" / "gta3.img") as img:

        def textures_of(txd: str) -> list[EncodedTexture] | None:
            key = txd.lower()
            if key not in cache:
                entry = img.by_name.get(key + ".txd")
                try:
                    cache[key] = None if entry is None else read_txd(img.read(entry))
                except TxdError:
                    cache[key] = None
            return cache[key]

        missing: list[str] = []
        for look in names:
            spec = looks[look]
            found = [
                t for t in (textures_of(spec.txd) or []) if t.name.lower() == spec.texture.lower()
            ]
            if found:
                out[look] = found[0]
            else:
                missing.append(look)
        if missing:
            # Slow path: every TXD in the archive, largest texture of that name wins.
            best: dict[str, EncodedTexture] = {}
            want = {looks[look].texture.lower() for look in missing}
            for entry in img.iter_extension("txd"):
                try:
                    texs = read_txd(img.read(entry))
                except TxdError:
                    continue
                for t in texs:
                    k = t.name.lower()
                    if k in want and (
                        k not in best or t.width * t.height > best[k].width * best[k].height
                    ):
                        best[k] = t
            for look in missing:
                found_t = best.get(looks[look].texture.lower())
                if found_t is None:
                    problems.append(f"{look}: texture {looks[look].texture!r} not in gta3.img")
                else:
                    out[look] = found_t
                    problems.append(
                        f"{look}: {looks[look].texture!r} not in {looks[look].txd}.txd, "
                        "taken from another dictionary"
                    )
    return out, problems
