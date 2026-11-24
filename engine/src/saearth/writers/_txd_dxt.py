"""Pure-Python DXT1 / DXT5 block encoder and box-filter mipmap generation for the TXD writer.

Own code, written from the public block format description (S3TC as documented for
Direct3D): no code from GPL texture tools. NumPy is not used; the project did not
have it when this was written, and the encoder is fast enough for map textures
(about 1 s for 512 x 512 with a full mip chain).

Pixels are RGBA8, 4 bytes per pixel, rows top to bottom, left to right.

Colour endpoints: principal axis of the block's colours (power iteration on the
covariance matrix), endpoints at the extreme projections, then one least-squares
refit of the endpoints for the chosen indices; the better of the two is kept. Index
choice and error use the bit-replicated 565 expansion that Direct3D uses. All float
arithmetic is IEEE double in a fixed order, so output is deterministic.

Block mode rules (they keep every decoder, including rwfury's, in agreement):

- Opaque colour blocks (DXT1 without alpha, and every DXT5 colour block) are written
  in 4-colour mode, c0 > c1. When both endpoints quantise to the same 565 value the
  block is written with every index 0, which decodes the same in either mode.
- DXT1 with 1-bit alpha: a pixel with alpha < 128 is transparent (index 3 in
  3-colour mode, c0 <= c1, decodes to RGBA 0,0,0,0); a block with no transparent pixel
  uses 4-colour mode. Alpha values between 1 and 254 are thresholded, not dithered.
- DXT5 alpha: the better of the 8-value mode (a0 > a1, endpoints min and max) and the
  6-value mode (a0 <= a1, with exact 0 and 255) is kept.
"""

from __future__ import annotations

import struct

BLOCK_DXT1 = 8
BLOCK_DXT5 = 16
ALPHA_THRESHOLD = 128  # DXT1 1-bit alpha: alpha below this is transparent

_EXP5 = [(v << 3) | (v >> 2) for v in range(32)]
_EXP6 = [(v << 2) | (v >> 4) for v in range(64)]


def mip_dimensions(width: int, height: int) -> list[tuple[int, int]]:
    """Full chain down to 1 x 1; the short side stays at 1 once it gets there."""
    dims = [(width, height)]
    while width > 1 or height > 1:
        width, height = max(1, width // 2), max(1, height // 2)
        dims.append((width, height))
    return dims


def downsample(pixels: bytes, width: int, height: int) -> bytes:
    """Box filter to the next mip level (2 x 2, or 2 x 1 when one side is 1).

    Integer average per channel, rounded half up. Alpha is averaged like the colour
    channels (no premultiplication).
    """
    nw, nh = max(1, width // 2), max(1, height // 2)
    stride = width * 4
    out = bytearray()
    if width > 1 and height > 1:
        for y in range(nh):
            r0 = pixels[2 * y * stride : (2 * y + 1) * stride]
            r1 = pixels[(2 * y + 1) * stride : (2 * y + 2) * stride]
            s = [a + b for a, b in zip(r0, r1, strict=True)]
            out += bytes(
                (s[((j >> 2) << 3) + (j & 3)] + s[((j >> 2) << 3) + 4 + (j & 3)] + 2) >> 2
                for j in range(nw * 4)
            )
    elif width > 1:  # one row
        out += bytes(
            (pixels[((j >> 2) << 3) + (j & 3)] + pixels[((j >> 2) << 3) + 4 + (j & 3)] + 1) >> 1
            for j in range(nw * 4)
        )
    else:  # one column
        for y in range(nh):
            out += bytes(
                (a + b + 1) >> 1
                for a, b in zip(
                    pixels[2 * y * 4 : 2 * y * 4 + 4],
                    pixels[(2 * y + 1) * 4 : (2 * y + 2) * 4],
                    strict=True,
                )
            )
    return bytes(out)


def mip_chain(pixels: bytes, width: int, height: int) -> list[bytes]:
    """Level 0 followed by every box-filtered level down to 1 x 1."""
    levels = [bytes(pixels)]
    for w, h in mip_dimensions(width, height)[:-1]:
        levels.append(downsample(levels[-1], w, h))
    return levels


# ---------------------------------------------------------------------------
# Colour blocks
# ---------------------------------------------------------------------------


def _quantise(r: float, g: float, b: float) -> int:
    rq = min(31, max(0, int(r * 31.0 / 255.0 + 0.5)))
    gq = min(63, max(0, int(g * 63.0 / 255.0 + 0.5)))
    bq = min(31, max(0, int(b * 31.0 / 255.0 + 0.5)))
    return (rq << 11) | (gq << 5) | bq


def _expand(c: int) -> tuple[int, int, int]:
    return _EXP5[c >> 11], _EXP6[(c >> 5) & 63], _EXP5[c & 31]


def _palette(q0: int, q1: int, four: bool) -> list[tuple[int, int, int]]:
    r0, g0, b0 = _expand(q0)
    r1, g1, b1 = _expand(q1)
    if four:
        return [
            (r0, g0, b0),
            (r1, g1, b1),
            ((2 * r0 + r1) // 3, (2 * g0 + g1) // 3, (2 * b0 + b1) // 3),
            ((r0 + 2 * r1) // 3, (g0 + 2 * g1) // 3, (b0 + 2 * b1) // 3),
        ]
    return [(r0, g0, b0), (r1, g1, b1), ((r0 + r1) // 2, (g0 + g1) // 2, (b0 + b1) // 2)]


# Fraction of endpoint 0 in each palette entry, for the least-squares refit.
_W4 = (1.0, 0.0, 2.0 / 3.0, 1.0 / 3.0)
_W3 = (1.0, 0.0, 0.5)


def _assign(
    pts: list[tuple[int, int, int]], pal: list[tuple[int, int, int]]
) -> tuple[list[int], int]:
    idx: list[int] = []
    err = 0
    for r, g, b in pts:
        best = 0
        best_d = 1 << 30
        for k, (pr, pg, pb) in enumerate(pal):
            d = (r - pr) * (r - pr) + (g - pg) * (g - pg) + (b - pb) * (b - pb)
            if d < best_d:
                best_d = d
                best = k
        idx.append(best)
        err += best_d
    return idx, err


def _principal_endpoints(
    pts: list[tuple[int, int, int]],
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    n = len(pts)
    mr = sum(p[0] for p in pts) / n
    mg = sum(p[1] for p in pts) / n
    mb = sum(p[2] for p in pts) / n
    crr = crg = crb = cgg = cgb = cbb = 0.0
    for r, g, b in pts:
        dr, dg, db = r - mr, g - mg, b - mb
        crr += dr * dr
        crg += dr * dg
        crb += dr * db
        cgg += dg * dg
        cgb += dg * db
        cbb += db * db
    # start from the row of the largest variance, then power-iterate
    if crr >= cgg and crr >= cbb:
        vr, vg, vb = crr, crg, crb
    elif cgg >= cbb:
        vr, vg, vb = crg, cgg, cgb
    else:
        vr, vg, vb = crb, cgb, cbb
    for _ in range(4):
        nr = crr * vr + crg * vg + crb * vb
        ng = crg * vr + cgg * vg + cgb * vb
        nb = crb * vr + cgb * vg + cbb * vb
        m = max(abs(nr), abs(ng), abs(nb))
        if m == 0.0:
            break
        vr, vg, vb = nr / m, ng / m, nb / m
    norm = (vr * vr + vg * vg + vb * vb) ** 0.5
    if norm == 0.0:
        return (mr, mg, mb), (mr, mg, mb)
    vr, vg, vb = vr / norm, vg / norm, vb / norm
    lo = hi = 0.0
    for r, g, b in pts:
        t = (r - mr) * vr + (g - mg) * vg + (b - mb) * vb
        if t < lo:
            lo = t
        elif t > hi:
            hi = t
    return (mr + hi * vr, mg + hi * vg, mb + hi * vb), (mr + lo * vr, mg + lo * vg, mb + lo * vb)


def _refit(
    pts: list[tuple[int, int, int]], idx: list[int], weights: tuple[float, ...]
) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
    aa = ab = bb = 0.0
    ar = ag = ab_ = br = bg = bb_ = 0.0
    for (r, g, b), k in zip(pts, idx, strict=True):
        w = weights[k]
        v = 1.0 - w
        aa += w * w
        ab += w * v
        bb += v * v
        ar += w * r
        ag += w * g
        ab_ += w * b
        br += v * r
        bg += v * g
        bb_ += v * b
    det = aa * bb - ab * ab
    if abs(det) < 1e-9:
        return None
    f = 1.0 / det
    e0 = ((ar * bb - br * ab) * f, (ag * bb - bg * ab) * f, (ab_ * bb - bb_ * ab) * f)
    e1 = ((br * aa - ar * ab) * f, (bg * aa - ag * ab) * f, (bb_ * aa - ab_ * ab) * f)
    return e0, e1


def _fit_colours(pts: list[tuple[int, int, int]], four: bool) -> tuple[int, int, list[int]]:
    """Endpoints (q0, q1, as 565) and one index per point, in palette order of (q0, q1)."""
    weights = _W4 if four else _W3
    e0, e1 = _principal_endpoints(pts)
    q0, q1 = _quantise(*e0), _quantise(*e1)
    idx, err = _assign(pts, _palette(q0, q1, four))
    if err:
        fit = _refit(pts, idx, weights)
        if fit is not None:
            p0, p1 = _quantise(*fit[0]), _quantise(*fit[1])
            if (p0, p1) != (q0, q1):
                idx2, err2 = _assign(pts, _palette(p0, p1, four))
                if err2 < err:
                    q0, q1, idx = p0, p1, idx2
    return q0, q1, idx


def encode_colour_block(slots: list[tuple[int, int, int, int]], transparent: list[int]) -> bytes:
    """One 8-byte colour block.

    ``slots`` holds (slot, r, g, b) for the pixels to fit, slot = y * 4 + x inside the
    block. ``transparent`` lists slots that must decode as transparent (DXT1 only);
    when it is non-empty the block is written in 3-colour mode. Slots in neither list
    (outside a texture smaller than 4 x 4) get index 0.
    """
    four = not transparent
    bits = 0
    if slots:
        pts = [(r, g, b) for _s, r, g, b in slots]
        q0, q1, idx = _fit_colours(pts, four)
        if four:
            if q0 == q1:
                idx = [0] * len(idx)
            elif q0 < q1:
                q0, q1 = q1, q0
                idx = [k ^ 1 for k in idx]  # 0<->1, 2<->3
        elif q0 > q1:
            q0, q1 = q1, q0
            idx = [k ^ 1 if k < 2 else k for k in idx]
        for (s, _r, _g, _b), k in zip(slots, idx, strict=True):
            bits |= k << (2 * s)
    else:
        q0 = q1 = 0  # c0 <= c1: 3-colour mode, index 3 transparent
    for s in transparent:
        bits |= 3 << (2 * s)
    return struct.pack("<HHI", q0, q1, bits)


# ---------------------------------------------------------------------------
# DXT5 alpha blocks
# ---------------------------------------------------------------------------


def _alpha_palette(a0: int, a1: int) -> list[int]:
    if a0 > a1:
        return [a0, a1] + [((7 - i) * a0 + i * a1) // 7 for i in range(1, 7)]
    return [a0, a1] + [((5 - i) * a0 + i * a1) // 5 for i in range(1, 5)] + [0, 255]


def _alpha_assign(values: list[int], pal: list[int]) -> tuple[list[int], int]:
    idx: list[int] = []
    err = 0
    for a in values:
        best = 0
        best_d = 1 << 30
        for k, p in enumerate(pal):
            d = (a - p) * (a - p)
            if d < best_d:
                best_d = d
                best = k
        idx.append(best)
        err += best_d
    return idx, err


def encode_alpha_block(slots: list[tuple[int, int]]) -> bytes:
    """One 8-byte DXT5 alpha block from (slot, alpha) pairs; missing slots get index 0."""
    values = [a for _s, a in slots]
    if not values:
        return bytes(8)
    lo, hi = min(values), max(values)
    if lo == hi:
        a0, a1, idx = lo, lo, [0] * len(values)
    else:
        a0, a1 = hi, lo
        idx, err = _alpha_assign(values, _alpha_palette(a0, a1))
        inner = [a for a in values if 0 < a < 255]
        if err and len(inner) < len(values):
            b0, b1 = (min(inner), max(inner)) if inner else (0, 0)
            idx6, err6 = _alpha_assign(values, _alpha_palette(b0, b1))
            if err6 < err:
                a0, a1, idx = b0, b1, idx6
    bits = 0
    for (s, _a), k in zip(slots, idx, strict=True):
        bits |= k << (3 * s)
    return bytes((a0, a1)) + bits.to_bytes(6, "little")


# ---------------------------------------------------------------------------
# Whole levels
# ---------------------------------------------------------------------------


def _blocks(pixels: bytes, width: int, height: int) -> list[list[tuple[int, int, int, int, int]]]:
    """Per 4 x 4 block, in row-major block order: (slot, r, g, b, a) for its pixels."""
    out: list[list[tuple[int, int, int, int, int]]] = []
    stride = width * 4
    for by in range(0, height, 4):
        rows = [
            (py * 4, pixels[(by + py) * stride : (by + py + 1) * stride])
            for py in range(min(4, height - by))
        ]
        for bx in range(0, width, 4):
            n = min(4, width - bx)
            block: list[tuple[int, int, int, int, int]] = []
            for base, row in rows:
                o = bx * 4
                for px in range(n):
                    p = o + px * 4
                    block.append((base + px, row[p], row[p + 1], row[p + 2], row[p + 3]))
            out.append(block)
    return out


def encode_dxt1(pixels: bytes, width: int, height: int, *, alpha: bool) -> bytes:
    """One DXT1 level. With ``alpha``, pixels with alpha < 128 become transparent."""
    out = bytearray()
    for block in _blocks(pixels, width, height):
        if alpha:
            slots = [(s, r, g, b) for s, r, g, b, a in block if a >= ALPHA_THRESHOLD]
            clear = [s for s, _r, _g, _b, a in block if a < ALPHA_THRESHOLD]
        else:
            slots = [(s, r, g, b) for s, r, g, b, _a in block]
            clear = []
        out += encode_colour_block(slots, clear)
    return bytes(out)


def encode_dxt5(pixels: bytes, width: int, height: int) -> bytes:
    """One DXT5 level (interpolated alpha, 4-colour colour block)."""
    out = bytearray()
    for block in _blocks(pixels, width, height):
        out += encode_alpha_block([(s, a) for s, _r, _g, _b, a in block])
        out += encode_colour_block([(s, r, g, b) for s, r, g, b, _a in block], [])
    return bytes(out)
