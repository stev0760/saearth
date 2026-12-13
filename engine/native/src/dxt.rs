//! DXT1 / DXT5 block encoder and box-filter mip chain: a port of
//! `engine/src/saearth/writers/_txd_dxt.py`, which stays the reference.
//!
//! The output must be the same bytes as the Python code for every input, so this file
//! follows it step by step:
//!
//! - every float is an IEEE double and every float expression is evaluated in the same
//!   order as in Python (Rust never fuses a multiply and an add on its own, and there is
//!   no fast-math here);
//! - `int(x)` in Python truncates toward zero, as `x as i64` does here; the values are
//!   clamped right after, so the saturation of `as` for huge values cannot matter;
//! - every argmin keeps the first index on a tie (strict `<`), as the Python loops do;
//! - the norm in the principal-axis fit is `x ** 0.5` in Python, which calls the C
//!   library's `pow`. Here it is `powf` with an exponent hidden behind `black_box`, so
//!   the compiler cannot turn it into `sqrt` and the same C library `pow` is called.
//!
//! Pixels are RGBA8, 4 bytes per pixel, rows top to bottom, left to right.

use std::fmt;
use std::hint::black_box;

use rayon::prelude::*;

pub const BLOCK_DXT1: usize = 8;
pub const BLOCK_DXT5: usize = 16;
/// DXT1 1-bit alpha: alpha below this is transparent.
pub const ALPHA_THRESHOLD: u8 = 128;
/// Largest side accepted, well above the TXD writer's limit of 2048.
pub const MAX_SIDE: usize = 1 << 15;

/// A bad argument (size or length); shown to Python as `ValueError`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Error(pub String);

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for Error {}

/// The compressed formats the TXD writer stores.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Format {
    /// Opaque DXT1 (4-colour blocks).
    Dxt1,
    /// DXT1 with 1-bit alpha (alpha < 128 is transparent).
    Dxt1Alpha,
    /// DXT5 (interpolated alpha).
    Dxt5,
}

/// One texture for [`encode_textures`]: level 0 pixels, size, format, mip chain or not.
#[derive(Debug, Clone, Copy)]
pub struct Job<'a> {
    pub pixels: &'a [u8],
    pub width: usize,
    pub height: usize,
    pub format: Format,
    pub mipmaps: bool,
}

fn check(pixels: &[u8], width: usize, height: usize) -> Result<(), Error> {
    if !(1..=MAX_SIDE).contains(&width) || !(1..=MAX_SIDE).contains(&height) {
        return Err(Error(format!(
            "texture size {width} x {height} must be 1..{MAX_SIDE} on each side"
        )));
    }
    let want = width * height * 4;
    if pixels.len() != want {
        return Err(Error(format!(
            "pixels hold {} bytes, {width} x {height} RGBA needs {want}",
            pixels.len()
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Mip chain
// ---------------------------------------------------------------------------

/// Full chain down to 1 x 1; the short side stays at 1 once it gets there.
pub fn mip_dimensions(width: usize, height: usize) -> Vec<(usize, usize)> {
    let (mut w, mut h) = (width, height);
    let mut dims = vec![(w, h)];
    while w > 1 || h > 1 {
        w = (w / 2).max(1);
        h = (h / 2).max(1);
        dims.push((w, h));
    }
    dims
}

/// Box filter to the next mip level (2 x 2, or 2 x 1 when one side is 1). Integer
/// average per channel, rounded half up; an odd last column or row is dropped, as in
/// the Python code.
pub fn downsample(pixels: &[u8], width: usize, height: usize) -> Result<Vec<u8>, Error> {
    check(pixels, width, height)?;
    if width == 1 && height == 1 {
        return Err(Error("a 1 x 1 level has no next mip level".to_string()));
    }
    let nw = (width / 2).max(1);
    let nh = (height / 2).max(1);
    let stride = width * 4;
    let mut out = Vec::with_capacity(nw * nh * 4);
    if width > 1 && height > 1 {
        for y in 0..nh {
            let r0 = &pixels[2 * y * stride..(2 * y + 1) * stride];
            let r1 = &pixels[(2 * y + 1) * stride..(2 * y + 2) * stride];
            for j in 0..nw * 4 {
                let a = ((j >> 2) << 3) + (j & 3);
                let b = a + 4;
                let sa = u32::from(r0[a]) + u32::from(r1[a]);
                let sb = u32::from(r0[b]) + u32::from(r1[b]);
                out.push(((sa + sb + 2) >> 2) as u8);
            }
        }
    } else if width > 1 {
        for j in 0..nw * 4 {
            let a = ((j >> 2) << 3) + (j & 3);
            out.push(((u32::from(pixels[a]) + u32::from(pixels[a + 4]) + 1) >> 1) as u8);
        }
    } else {
        for y in 0..nh {
            for c in 0..4 {
                let a = u32::from(pixels[2 * y * 4 + c]);
                let b = u32::from(pixels[(2 * y + 1) * 4 + c]);
                out.push(((a + b + 1) >> 1) as u8);
            }
        }
    }
    Ok(out)
}

/// Level 0 followed by every box-filtered level down to 1 x 1.
pub fn mip_chain(pixels: &[u8], width: usize, height: usize) -> Result<Vec<Vec<u8>>, Error> {
    check(pixels, width, height)?;
    let dims = mip_dimensions(width, height);
    let mut levels = vec![pixels.to_vec()];
    for &(w, h) in &dims[..dims.len() - 1] {
        let next = downsample(&levels[levels.len() - 1], w, h)?;
        levels.push(next);
    }
    Ok(levels)
}

// ---------------------------------------------------------------------------
// Colour blocks
// ---------------------------------------------------------------------------

const fn exp5() -> [i32; 32] {
    let mut t = [0; 32];
    let mut v = 0;
    while v < 32 {
        t[v] = ((v << 3) | (v >> 2)) as i32;
        v += 1;
    }
    t
}

const fn exp6() -> [i32; 64] {
    let mut t = [0; 64];
    let mut v = 0;
    while v < 64 {
        t[v] = ((v << 2) | (v >> 4)) as i32;
        v += 1;
    }
    t
}

const EXP5: [i32; 32] = exp5();
const EXP6: [i32; 64] = exp6();

pub type Rgb = [i32; 3];
pub type Vec3 = [f64; 3];

/// `int(x)` (toward zero) clamped to 0..=hi, as `min(hi, max(0, int(x)))`.
fn trunc_clamp(x: f64, hi: i64) -> u16 {
    (x as i64).clamp(0, hi) as u16
}

pub fn quantise(c: Vec3) -> u16 {
    let rq = trunc_clamp(c[0] * 31.0 / 255.0 + 0.5, 31);
    let gq = trunc_clamp(c[1] * 63.0 / 255.0 + 0.5, 63);
    let bq = trunc_clamp(c[2] * 31.0 / 255.0 + 0.5, 31);
    (rq << 11) | (gq << 5) | bq
}

fn expand(c: u16) -> Rgb {
    let c = usize::from(c);
    [EXP5[c >> 11], EXP6[(c >> 5) & 63], EXP5[c & 31]]
}

/// The palette of (q0, q1): 4 entries in 4-colour mode, 3 otherwise.
fn palette(q0: u16, q1: u16, four: bool) -> ([Rgb; 4], usize) {
    let [r0, g0, b0] = expand(q0);
    let [r1, g1, b1] = expand(q1);
    if four {
        (
            [
                [r0, g0, b0],
                [r1, g1, b1],
                [(2 * r0 + r1) / 3, (2 * g0 + g1) / 3, (2 * b0 + b1) / 3],
                [(r0 + 2 * r1) / 3, (g0 + 2 * g1) / 3, (b0 + 2 * b1) / 3],
            ],
            4,
        )
    } else {
        (
            [
                [r0, g0, b0],
                [r1, g1, b1],
                [(r0 + r1) / 2, (g0 + g1) / 2, (b0 + b1) / 2],
                [0, 0, 0],
            ],
            3,
        )
    }
}

// Fraction of endpoint 0 in each palette entry, for the least-squares refit.
const W4: [f64; 4] = [1.0, 0.0, 2.0 / 3.0, 1.0 / 3.0];
const W3: [f64; 4] = [1.0, 0.0, 0.5, 0.0];

/// Nearest palette entry per point (first one on a tie) and the summed squared error.
fn assign(pts: &[Rgb], pal: &[Rgb]) -> ([u8; 16], i64) {
    let mut idx = [0u8; 16];
    let mut err: i64 = 0;
    for (i, p) in pts.iter().enumerate() {
        let mut best = 0usize;
        let mut best_d: i32 = 1 << 30;
        for (k, q) in pal.iter().enumerate() {
            let dr = p[0] - q[0];
            let dg = p[1] - q[1];
            let db = p[2] - q[2];
            let d = dr * dr + dg * dg + db * db;
            if d < best_d {
                best_d = d;
                best = k;
            }
        }
        idx[i] = best as u8;
        err += i64::from(best_d);
    }
    (idx, err)
}

/// Python's `x ** 0.5`: the C library's `pow(x, 0.5)`. With a constant exponent LLVM
/// would rewrite `powf(0.5)` as `sqrt`, which is not always the same double (on the
/// Windows C runtime about 0.2 % of the values in 1..3 differ); `black_box` hides the
/// exponent so the library `pow` is called, the one CPython calls on the same platform.
pub fn pow_half(x: f64) -> f64 {
    x.powf(black_box(0.5))
}

pub fn principal_endpoints(pts: &[Rgb]) -> (Vec3, Vec3) {
    // Python: sum(ints) / n, a correctly rounded division of two exact integers.
    let n = pts.len() as f64;
    let (mut sr, mut sg, mut sb) = (0i64, 0i64, 0i64);
    for p in pts {
        sr += i64::from(p[0]);
        sg += i64::from(p[1]);
        sb += i64::from(p[2]);
    }
    let mr = sr as f64 / n;
    let mg = sg as f64 / n;
    let mb = sb as f64 / n;
    let (mut crr, mut crg, mut crb, mut cgg, mut cgb, mut cbb) = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
    for p in pts {
        let dr = f64::from(p[0]) - mr;
        let dg = f64::from(p[1]) - mg;
        let db = f64::from(p[2]) - mb;
        crr += dr * dr;
        crg += dr * dg;
        crb += dr * db;
        cgg += dg * dg;
        cgb += dg * db;
        cbb += db * db;
    }
    // Start from the row of the largest variance, then power-iterate.
    let (mut vr, mut vg, mut vb) = if crr >= cgg && crr >= cbb {
        (crr, crg, crb)
    } else if cgg >= cbb {
        (crg, cgg, cgb)
    } else {
        (crb, cgb, cbb)
    };
    for _ in 0..4 {
        let nr = crr * vr + crg * vg + crb * vb;
        let ng = crg * vr + cgg * vg + cgb * vb;
        let nb = crb * vr + cgb * vg + cbb * vb;
        // Python max(): the first of equal values is kept.
        let mut m = nr.abs();
        if ng.abs() > m {
            m = ng.abs();
        }
        if nb.abs() > m {
            m = nb.abs();
        }
        if m == 0.0 {
            break;
        }
        vr = nr / m;
        vg = ng / m;
        vb = nb / m;
    }
    // Python `x ** 0.5` is C `pow(x, 0.5)`; keep it a pow call (see the module notes).
    let norm = pow_half(vr * vr + vg * vg + vb * vb);
    if norm == 0.0 {
        return ([mr, mg, mb], [mr, mg, mb]);
    }
    vr /= norm;
    vg /= norm;
    vb /= norm;
    let (mut lo, mut hi) = (0.0f64, 0.0f64);
    for p in pts {
        let t =
            (f64::from(p[0]) - mr) * vr + (f64::from(p[1]) - mg) * vg + (f64::from(p[2]) - mb) * vb;
        if t < lo {
            lo = t;
        } else if t > hi {
            hi = t;
        }
    }
    (
        [mr + hi * vr, mg + hi * vg, mb + hi * vb],
        [mr + lo * vr, mg + lo * vg, mb + lo * vb],
    )
}

fn refit(pts: &[Rgb], idx: &[u8], weights: &[f64; 4]) -> Option<(Vec3, Vec3)> {
    // Names follow the Python code: `ab` is the sum of w*v, `ab_` the sum of w*b.
    let (mut aa, mut ab, mut bb) = (0.0f64, 0.0f64, 0.0f64);
    let (mut ar, mut ag, mut ab_, mut br, mut bg, mut bb_) = (0.0f64, 0.0, 0.0, 0.0, 0.0, 0.0);
    for (p, &k) in pts.iter().zip(idx) {
        let w = weights[usize::from(k)];
        let v = 1.0 - w;
        let (r, g, b) = (f64::from(p[0]), f64::from(p[1]), f64::from(p[2]));
        aa += w * w;
        ab += w * v;
        bb += v * v;
        ar += w * r;
        ag += w * g;
        ab_ += w * b;
        br += v * r;
        bg += v * g;
        bb_ += v * b;
    }
    let det = aa * bb - ab * ab;
    if det.abs() < 1e-9 {
        return None;
    }
    let f = 1.0 / det;
    let e0 = [
        (ar * bb - br * ab) * f,
        (ag * bb - bg * ab) * f,
        (ab_ * bb - bb_ * ab) * f,
    ];
    let e1 = [
        (br * aa - ar * ab) * f,
        (bg * aa - ag * ab) * f,
        (bb_ * aa - ab_ * ab) * f,
    ];
    Some((e0, e1))
}

/// The least-squares refit for the given indices, for the gate's check of the float
/// steps (the Python `_refit` with the 4- or 3-colour weights).
pub fn refit_for_check(pts: &[Rgb], idx: &[u8], four: bool) -> Result<Option<(Vec3, Vec3)>, Error> {
    let top = if four { 4 } else { 3 };
    if pts.is_empty() || pts.len() > 16 || idx.len() != pts.len() || idx.iter().any(|&k| k >= top) {
        return Err(Error(
            "refit needs 1..16 points and one valid index per point".to_string(),
        ));
    }
    Ok(refit(pts, idx, if four { &W4 } else { &W3 }))
}

/// Endpoints (q0, q1, as 565) and one index per point, in palette order of (q0, q1).
fn fit_colours(pts: &[Rgb], four: bool) -> (u16, u16, [u8; 16]) {
    let weights = if four { &W4 } else { &W3 };
    let (e0, e1) = principal_endpoints(pts);
    let (mut q0, mut q1) = (quantise(e0), quantise(e1));
    let (pal, len) = palette(q0, q1, four);
    let (mut idx, err) = assign(pts, &pal[..len]);
    if err != 0
        && let Some((f0, f1)) = refit(pts, &idx[..pts.len()], weights)
    {
        let (p0, p1) = (quantise(f0), quantise(f1));
        if (p0, p1) != (q0, q1) {
            let (pal2, len2) = palette(p0, p1, four);
            let (idx2, err2) = assign(pts, &pal2[..len2]);
            if err2 < err {
                q0 = p0;
                q1 = p1;
                idx = idx2;
            }
        }
    }
    (q0, q1, idx)
}

/// One 8-byte colour block. `slots` and `pts` are the pixels to fit (slot = y * 4 + x
/// inside the block); `transparent` lists slots that decode as transparent (DXT1 only),
/// and when it is non-empty the block is written in 3-colour mode.
fn encode_colour_block(slots: &[u8], pts: &[Rgb], transparent: &[u8]) -> [u8; 8] {
    let four = transparent.is_empty();
    let mut bits: u32 = 0;
    let (q0, q1);
    if pts.is_empty() {
        // c0 <= c1: 3-colour mode, index 3 transparent.
        q0 = 0;
        q1 = 0;
    } else {
        let (mut a, mut b, mut idx) = fit_colours(pts, four);
        let n = pts.len();
        if four {
            if a == b {
                idx = [0; 16];
            } else if a < b {
                std::mem::swap(&mut a, &mut b);
                for k in &mut idx[..n] {
                    *k ^= 1; // 0<->1, 2<->3
                }
            }
        } else if a > b {
            std::mem::swap(&mut a, &mut b);
            for k in &mut idx[..n] {
                if *k < 2 {
                    *k ^= 1;
                }
            }
        }
        for (&s, &k) in slots.iter().zip(&idx[..n]) {
            bits |= u32::from(k) << (2 * u32::from(s));
        }
        q0 = a;
        q1 = b;
    }
    for &s in transparent {
        bits |= 3 << (2 * u32::from(s));
    }
    let mut out = [0u8; 8];
    out[0..2].copy_from_slice(&q0.to_le_bytes());
    out[2..4].copy_from_slice(&q1.to_le_bytes());
    out[4..8].copy_from_slice(&bits.to_le_bytes());
    out
}

// ---------------------------------------------------------------------------
// DXT5 alpha blocks
// ---------------------------------------------------------------------------

fn alpha_palette(a0: i32, a1: i32) -> [i32; 8] {
    let mut p = [a0, a1, 0, 0, 0, 0, 0, 0];
    if a0 > a1 {
        for i in 1..7 {
            p[1 + i] = ((7 - i as i32) * a0 + i as i32 * a1) / 7;
        }
    } else {
        for i in 1..5 {
            p[1 + i] = ((5 - i as i32) * a0 + i as i32 * a1) / 5;
        }
        p[6] = 0;
        p[7] = 255;
    }
    p
}

fn alpha_assign(values: &[i32], pal: &[i32; 8]) -> ([u8; 16], i64) {
    let mut idx = [0u8; 16];
    let mut err: i64 = 0;
    for (i, &a) in values.iter().enumerate() {
        let mut best = 0usize;
        let mut best_d: i32 = 1 << 30;
        for (k, &p) in pal.iter().enumerate() {
            let d = (a - p) * (a - p);
            if d < best_d {
                best_d = d;
                best = k;
            }
        }
        idx[i] = best as u8;
        err += i64::from(best_d);
    }
    (idx, err)
}

/// One 8-byte DXT5 alpha block from the slots and alphas; missing slots get index 0.
fn encode_alpha_block(slots: &[u8], values: &[i32]) -> [u8; 8] {
    if values.is_empty() {
        return [0; 8];
    }
    let n = values.len();
    let lo = *values.iter().min().unwrap_or(&0);
    let hi = *values.iter().max().unwrap_or(&0);
    let (a0, a1, idx);
    if lo == hi {
        a0 = lo;
        a1 = lo;
        idx = [0u8; 16];
    } else {
        let (mut c0, mut c1) = (hi, lo);
        let (mut best_idx, err) = alpha_assign(values, &alpha_palette(c0, c1));
        let mut inner = [0i32; 16];
        let mut m = 0;
        for &a in values {
            if 0 < a && a < 255 {
                inner[m] = a;
                m += 1;
            }
        }
        if err != 0 && m < n {
            let (b0, b1) = if m > 0 {
                let inner = &inner[..m];
                (
                    *inner.iter().min().unwrap_or(&0),
                    *inner.iter().max().unwrap_or(&0),
                )
            } else {
                (0, 0)
            };
            let (idx6, err6) = alpha_assign(values, &alpha_palette(b0, b1));
            if err6 < err {
                c0 = b0;
                c1 = b1;
                best_idx = idx6;
            }
        }
        a0 = c0;
        a1 = c1;
        idx = best_idx;
    }
    let mut bits: u64 = 0;
    for (&s, &k) in slots.iter().zip(&idx[..n]) {
        bits |= u64::from(k) << (3 * u32::from(s));
    }
    let mut out = [0u8; 8];
    out[0] = a0 as u8;
    out[1] = a1 as u8;
    out[2..8].copy_from_slice(&bits.to_le_bytes()[..6]);
    out
}

// ---------------------------------------------------------------------------
// Whole levels
// ---------------------------------------------------------------------------

/// The pixels of the block at (bx, by), in Python's order: rows, then columns, only
/// those inside the texture. Returns (slots, rgba, count).
fn gather(
    pixels: &[u8],
    width: usize,
    height: usize,
    bx: usize,
    by: usize,
) -> ([u8; 16], [[u8; 4]; 16], usize) {
    let mut slots = [0u8; 16];
    let mut rgba = [[0u8; 4]; 16];
    let mut n = 0;
    let rows = (height - by).min(4);
    let cols = (width - bx).min(4);
    for py in 0..rows {
        let row = (by + py) * width * 4;
        for px in 0..cols {
            let p = row + (bx + px) * 4;
            slots[n] = (py * 4 + px) as u8;
            rgba[n] = [pixels[p], pixels[p + 1], pixels[p + 2], pixels[p + 3]];
            n += 1;
        }
    }
    (slots, rgba, n)
}

fn encode_block(
    pixels: &[u8],
    width: usize,
    height: usize,
    bx: usize,
    by: usize,
    format: Format,
    out: &mut [u8],
) {
    let (slots, rgba, n) = gather(pixels, width, height, bx, by);
    match format {
        Format::Dxt1 | Format::Dxt5 => {
            let mut pts = [[0i32; 3]; 16];
            for i in 0..n {
                let c = rgba[i];
                pts[i] = [i32::from(c[0]), i32::from(c[1]), i32::from(c[2])];
            }
            if format == Format::Dxt5 {
                let mut alpha = [0i32; 16];
                for i in 0..n {
                    alpha[i] = i32::from(rgba[i][3]);
                }
                out[..8].copy_from_slice(&encode_alpha_block(&slots[..n], &alpha[..n]));
                out[8..16].copy_from_slice(&encode_colour_block(&slots[..n], &pts[..n], &[]));
            } else {
                out.copy_from_slice(&encode_colour_block(&slots[..n], &pts[..n], &[]));
            }
        }
        Format::Dxt1Alpha => {
            let mut opaque_slots = [0u8; 16];
            let mut pts = [[0i32; 3]; 16];
            let mut clear = [0u8; 16];
            let (mut m, mut c) = (0, 0);
            for i in 0..n {
                let px = rgba[i];
                if px[3] >= ALPHA_THRESHOLD {
                    opaque_slots[m] = slots[i];
                    pts[m] = [i32::from(px[0]), i32::from(px[1]), i32::from(px[2])];
                    m += 1;
                } else {
                    clear[c] = slots[i];
                    c += 1;
                }
            }
            out.copy_from_slice(&encode_colour_block(
                &opaque_slots[..m],
                &pts[..m],
                &clear[..c],
            ));
        }
    }
}

/// One level in `format`. Block rows are encoded in parallel; each writes its own part
/// of the output, so the bytes do not depend on the thread count.
pub fn encode_level(
    pixels: &[u8],
    width: usize,
    height: usize,
    format: Format,
) -> Result<Vec<u8>, Error> {
    check(pixels, width, height)?;
    let block = if format == Format::Dxt5 {
        BLOCK_DXT5
    } else {
        BLOCK_DXT1
    };
    let bw = width.div_ceil(4);
    let bh = height.div_ceil(4);
    let mut out = vec![0u8; bw * bh * block];
    out.par_chunks_mut(bw * block)
        .enumerate()
        .for_each(|(row, chunk)| {
            for (col, dst) in chunk.chunks_mut(block).enumerate() {
                encode_block(pixels, width, height, col * 4, row * 4, format, dst);
            }
        });
    Ok(out)
}

/// One DXT1 level. With `alpha`, pixels with alpha < 128 become transparent.
pub fn encode_dxt1(
    pixels: &[u8],
    width: usize,
    height: usize,
    alpha: bool,
) -> Result<Vec<u8>, Error> {
    let format = if alpha {
        Format::Dxt1Alpha
    } else {
        Format::Dxt1
    };
    encode_level(pixels, width, height, format)
}

/// One DXT5 level (interpolated alpha, 4-colour colour block).
pub fn encode_dxt5(pixels: &[u8], width: usize, height: usize) -> Result<Vec<u8>, Error> {
    encode_level(pixels, width, height, Format::Dxt5)
}

/// The stored levels of one texture, as `txd.encode_levels` makes them for a compressed
/// texture: the mip chain (or level 0 alone), each level encoded.
pub fn encode_texture(job: &Job<'_>) -> Result<Vec<Vec<u8>>, Error> {
    let levels = if job.mipmaps {
        mip_chain(job.pixels, job.width, job.height)?
    } else {
        check(job.pixels, job.width, job.height)?;
        vec![job.pixels.to_vec()]
    };
    let dims = mip_dimensions(job.width, job.height);
    levels
        .iter()
        .zip(dims)
        .map(|(data, (w, h))| encode_level(data, w, h, job.format))
        .collect()
}

/// Many textures across the rayon pool; results in input order. Every job is checked
/// first, so the error reported is always the one of the first bad job.
pub fn encode_textures(jobs: &[Job<'_>]) -> Result<Vec<Vec<Vec<u8>>>, Error> {
    for (i, job) in jobs.iter().enumerate() {
        check(job.pixels, job.width, job.height).map_err(|e| Error(format!("texture {i}: {e}")))?;
    }
    jobs.par_iter().map(encode_texture).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mip_dimensions_match_python() {
        assert_eq!(mip_dimensions(8, 2), vec![(8, 2), (4, 1), (2, 1), (1, 1)]);
        assert_eq!(mip_dimensions(1, 1), vec![(1, 1)]);
    }

    #[test]
    fn downsample_matches_known_values() {
        // The same cases as engine/tests/test_writers_txd.py.
        let px: Vec<u8> = vec![0, 10, 20, 255, 1, 11, 21, 255, 3, 13, 23, 0, 4, 14, 24, 0];
        assert_eq!(downsample(&px, 2, 2).unwrap(), vec![2, 12, 22, 128]);
        assert_eq!(
            downsample(&px, 4, 1).unwrap(),
            vec![1, 11, 21, 255, 4, 14, 24, 0]
        );
        assert_eq!(
            downsample(&px, 1, 4).unwrap(),
            vec![1, 11, 21, 255, 4, 14, 24, 0]
        );
    }

    #[test]
    fn flat_block_uses_index_zero() {
        let px = [200u8, 100, 50, 255].repeat(16);
        let out = encode_dxt1(&px, 4, 4, false).unwrap();
        assert_eq!(&out[4..8], &[0, 0, 0, 0]);
        assert_eq!(out[0..2], out[2..4]);
    }

    #[test]
    fn fully_transparent_dxt1_block() {
        let px = [9u8, 9, 9, 0].repeat(16);
        let out = encode_dxt1(&px, 4, 4, true).unwrap();
        assert_eq!(out, vec![0, 0, 0, 0, 0xff, 0xff, 0xff, 0xff]);
    }

    #[test]
    fn bad_lengths_are_errors() {
        assert!(encode_dxt1(&[0; 12], 2, 2, false).is_err());
        assert!(downsample(&[0; 4], 1, 1).is_err());
        assert!(encode_dxt5(&[], 0, 0).is_err());
    }

    #[test]
    fn batch_order_and_thread_count_do_not_change_bytes() {
        // A small deterministic generator (xorshift), so no extra crate is needed.
        let mut state: u64 = 0x9e37_79b9_7f4a_7c15;
        let mut next = || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 24) as u8
        };
        let sizes = [(4, 4), (8, 8), (16, 4), (32, 32), (64, 16)];
        let data: Vec<Vec<u8>> = sizes
            .iter()
            .map(|&(w, h)| (0..w * h * 4).map(|_| next()).collect())
            .collect();
        let formats = [Format::Dxt1, Format::Dxt1Alpha, Format::Dxt5];
        let jobs: Vec<Job<'_>> = sizes
            .iter()
            .zip(&data)
            .enumerate()
            .map(|(i, (&(width, height), pixels))| Job {
                pixels,
                width,
                height,
                format: formats[i % 3],
                mipmaps: i % 2 == 0,
            })
            .collect();
        let one_by_one: Vec<_> = jobs.iter().map(|j| encode_texture(j).unwrap()).collect();
        for threads in [1, 3, 8] {
            let pool = rayon::ThreadPoolBuilder::new()
                .num_threads(threads)
                .build()
                .unwrap();
            let batch = pool.install(|| encode_textures(&jobs).unwrap());
            assert_eq!(batch, one_by_one);
        }
    }
}
