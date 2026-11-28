"""Text for generated signs: fonts, shaping and rasterising (docs/spikes/26).

- ``fonts``: the bundled fonts (``data/fonts``, Noto, SIL Open Font License 1.1) and
  any extra font folder (``SAEARTH_FONTS_DIR``), picked per character by coverage;
- ``shape``: a name cleaned and length-limited, split into runs by font and
  direction, shaped with HarfBuzz (uharfbuzz, Apache-2.0), laid out in visual order;
- ``raster``: glyph outlines filled with a supersampled NumPy scanline rule, so the
  same text, fonts and library versions give the same pixels on every machine (no
  system font, no FreeType, no platform text API).

Map text (street and place names) is data, never instructions: it is only measured,
shaped and drawn.
"""

from saearth.text.fonts import FontSet, default_fonts_dirs, load_font_set
from saearth.text.raster import render_line, text_mask
from saearth.text.shape import ShapedLine, clean_name, shape_line

__all__ = [
    "FontSet",
    "ShapedLine",
    "clean_name",
    "default_fonts_dirs",
    "load_font_set",
    "render_line",
    "shape_line",
    "text_mask",
]
