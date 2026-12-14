//! Terrain and surface lookups of the build stages, point by point: the height of the
//! terrain mesh (`saearth.generate._roadgrade.sample_triangles`, the reference) and the
//! highest surface triangle over a point (`saearth.generate.roadride.SurfaceSampler.top`).
//!
//! Each point is worked out with the reference's own double operations in its order:
//! the same subtractions, products and quotients, written out one by one (no fused
//! multiply-add), `floor` and the integer clamps as numpy's, `np.clip`, `np.maximum`
//! and `np.where` as numpy decides ties, signed zeros and NaN. A point that is not
//! finite is not handled here: the functions return `false` and the caller takes the
//! Python path, which is the reference for such input.

/// Read access to an array of numbers, whatever holds them (a slice, or a Python
/// buffer read in place). Values come back as doubles: float32 widens exactly.
pub trait Values {
    fn len(&self) -> usize;
    fn at(&self, i: usize) -> f64;
    fn is_empty(&self) -> bool {
        self.len() == 0
    }
}

impl Values for [f64] {
    fn len(&self) -> usize {
        <[f64]>::len(self)
    }
    fn at(&self, i: usize) -> f64 {
        self[i]
    }
}

impl Values for [f32] {
    fn len(&self) -> usize {
        <[f32]>::len(self)
    }
    fn at(&self, i: usize) -> f64 {
        f64::from(self[i])
    }
}

/// Read access to an array of integers.
pub trait Ints {
    fn len(&self) -> usize;
    fn at(&self, i: usize) -> i64;
    fn is_empty(&self) -> bool {
        self.len() == 0
    }
}

impl Ints for [i64] {
    fn len(&self) -> usize {
        <[i64]>::len(self)
    }
    fn at(&self, i: usize) -> i64 {
        self[i]
    }
}

/// `np.clip(v, lo, hi)` for a finite `v`: `lo` only when `v < lo`, `hi` only when
/// `v > hi`, so a tie keeps `v` (and its sign of zero) as numpy does.
fn clip(v: f64, lo: f64, hi: f64) -> f64 {
    let v = if v < lo { lo } else { v };
    if v > hi { hi } else { v }
}

/// The terrain grid of `sample_triangles`: `rows` x `cols` heights, row-major, the
/// first node at (`x0`, `y0`), `spacing` apart.
pub struct Grid<'a, H: Values + ?Sized> {
    pub heights: &'a H,
    pub rows: usize,
    pub cols: usize,
    pub x0: f64,
    pub y0: f64,
    pub spacing: f64,
}

/// `sample_triangles(heights, spec, x, y)` into `out`. Returns false (and leaves `out`
/// partly written) when a coordinate is not finite or the grid is smaller than 2 x 2;
/// the caller then uses the reference.
pub fn sample_triangles<H: Values + ?Sized, X: Values + ?Sized, Y: Values + ?Sized>(
    grid: &Grid<'_, H>,
    x: &X,
    y: &Y,
    out: &mut [f64],
) -> bool {
    let n = out.len();
    if x.len() != n || y.len() != n || grid.rows < 2 || grid.cols < 2 {
        return false;
    }
    if grid.heights.len() != grid.rows * grid.cols {
        return false;
    }
    let cols_hi = (grid.cols - 1) as f64;
    let rows_hi = (grid.rows - 1) as f64;
    let c_max = (grid.cols - 2) as i64;
    let r_max = (grid.rows - 2) as i64;
    for (i, slot) in out.iter_mut().enumerate() {
        let (xi, yi) = (x.at(i), y.at(i));
        if !xi.is_finite() || !yi.is_finite() {
            return false;
        }
        let fx = clip((xi - grid.x0) / grid.spacing, 0.0, cols_hi);
        let fy = clip((yi - grid.y0) / grid.spacing, 0.0, rows_hi);
        if !fx.is_finite() || !fy.is_finite() {
            return false; // a spacing of zero: the reference decides
        }
        // fx, fy lie in [0, cols - 1]: floor converts to an integer exactly.
        let c = (fx.floor() as i64).min(c_max);
        let r = (fy.floor() as i64).min(r_max);
        let u = fx - c as f64;
        let v = fy - r as f64;
        let base = r as usize * grid.cols + c as usize;
        let a = grid.heights.at(base);
        let b = grid.heights.at(base + 1);
        let cc = grid.heights.at(base + grid.cols);
        let d = grid.heights.at(base + grid.cols + 1);
        // lower = a + u * (b - a) + v * (d - b); upper = a + v * (cc - a) + u * (d - cc)
        let lower = a + u * (b - a) + v * (d - b);
        let upper = a + v * (cc - a) + u * (d - cc);
        *slot = if u >= v { lower } else { upper };
    }
    true
}

/// The bins of a `SurfaceSampler`: triangles (n, 3, 3) row-major, the sorted bin key of
/// every (triangle, bin) pair and its triangle.
pub struct Sampler<'a, T: Values + ?Sized, K: Ints + ?Sized, O: Ints + ?Sized> {
    pub tris: &'a T,
    pub keys: &'a K,
    pub owner: &'a O,
    pub bin_m: f64,
    pub x0: f64,
    pub y0: f64,
    pub cols: i64,
}

/// First index in the sorted `keys` not below `key` (`side="left"`).
fn lower_bound<K: Ints + ?Sized>(keys: &K, key: i64) -> usize {
    let (mut lo, mut hi) = (0usize, keys.len());
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        if keys.at(mid) < key {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    lo
}

/// First index in the sorted `keys` above `key` (`side="right"`).
fn upper_bound<K: Ints + ?Sized>(keys: &K, key: i64) -> usize {
    let (mut lo, mut hi) = (0usize, keys.len());
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        if keys.at(mid) <= key {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    lo
}

/// The bin of a coordinate, `np.floor((v - v0) / bin_m).astype(np.int64)`, or None
/// where that is not a small integer (numpy's conversion then gives a value outside
/// every bin, as None does here).
fn bin_of(v: f64, v0: f64, bin_m: f64) -> Option<i64> {
    let f = ((v - v0) / bin_m).floor();
    if f.is_finite() && f.abs() < 4.0e18 {
        Some(f as i64)
    } else {
        None
    }
}

/// `SurfaceSampler.top(x, y, below)` into `out` (NaN where no triangle covers a point).
/// Returns false when a coordinate is not finite (the caller uses the reference).
pub fn surface_top<
    T: Values + ?Sized,
    K: Ints + ?Sized,
    O: Ints + ?Sized,
    X: Values + ?Sized,
    Y: Values + ?Sized,
    B: Values + ?Sized,
>(
    s: &Sampler<'_, T, K, O>,
    x: &X,
    y: &Y,
    below: Option<&B>,
    out: &mut [f64],
) -> bool {
    let n = out.len();
    if x.len() != n || y.len() != n || s.keys.len() != s.owner.len() {
        return false;
    }
    if let Some(cap) = below
        && cap.len() != n
        && cap.len() != 1
    {
        return false;
    }
    let ntri = s.tris.len() / 9;
    let eps = 1e-7;
    for (i, slot) in out.iter_mut().enumerate() {
        let (px, py) = (x.at(i), y.at(i));
        if !px.is_finite() || !py.is_finite() {
            return false;
        }
        *slot = f64::NAN;
        let (Some(col), Some(row)) = (bin_of(px, s.x0, s.bin_m), bin_of(py, s.y0, s.bin_m)) else {
            continue;
        };
        if col < 0 || col >= s.cols || row < 0 || row >= s.cols {
            continue;
        }
        let key = row * s.cols + col;
        let lo = lower_bound(s.keys, key);
        let hi = upper_bound(s.keys, key);
        if lo >= hi {
            continue;
        }
        let cap = below.map(|c| if c.len() == 1 { c.at(0) } else { c.at(i) });
        let mut best = f64::NEG_INFINITY;
        for pair in lo..hi {
            let t = s.owner.at(pair);
            if t < 0 || t as usize >= ntri {
                return false;
            }
            let k = t as usize * 9;
            let ax = s.tris.at(k);
            let ay = s.tris.at(k + 1);
            let az = s.tris.at(k + 2);
            let bx = s.tris.at(k + 3) - ax;
            let by = s.tris.at(k + 4) - ay;
            let bz = s.tris.at(k + 5);
            let cx = s.tris.at(k + 6) - ax;
            let cy = s.tris.at(k + 7) - ay;
            let cz = s.tris.at(k + 8);
            let det = bx * cy - by * cx;
            let solid = det.abs() > 1e-12;
            let safe = if solid { det } else { 1.0 };
            let dx = px - ax;
            let dy = py - ay;
            let u = (dx * cy - dy * cx) / safe;
            let v = (bx * dy - by * dx) / safe;
            let mut hit = solid && u >= -eps && v >= -eps && u + v <= 1.0 + eps;
            let z = az + u * (bz - az) + v * (cz - az);
            if let Some(c) = cap {
                hit = hit && z <= c;
            }
            let z = if hit { z } else { f64::NEG_INFINITY };
            // np.maximum(best, z): NaN wins, otherwise best only when strictly larger.
            best = if best.is_nan() || z.is_nan() {
                f64::NAN
            } else if best > z {
                best
            } else {
                z
            };
        }
        if best.is_finite() {
            *slot = best;
        }
    }
    true
}

/// `ring.far.surface_z(positions, triangles, xs, ys, take)` into `out`: per point the
/// highest (`take_max`) or lowest triangle over it, NaN where none is. Points are
/// bucketed on 100 m cells, each bucket in point order; triangles are visited in order,
/// each over the buckets its box touches (rows, then columns), with the reference's
/// barycentric expressions. Returns false for input it does not take (a coordinate or
/// position that is not finite, a triangle index out of range); the caller then uses
/// the reference.
pub fn mesh_surface_z<P: Values + ?Sized, X: Values + ?Sized, Y: Values + ?Sized>(
    positions: &P,
    triangles: &[i64],
    xs: &X,
    ys: &Y,
    take_max: bool,
    out: &mut [f64],
) -> bool {
    use std::collections::HashMap;
    let n = out.len();
    if xs.len() != n
        || ys.len() != n
        || !positions.len().is_multiple_of(3)
        || !triangles.len().is_multiple_of(3)
    {
        return false;
    }
    out.fill(f64::NAN);
    if n == 0 || triangles.is_empty() {
        return true;
    }
    let cell = 100.0;
    let mut buckets: HashMap<(i64, i64), Vec<usize>> = HashMap::new();
    for i in 0..n {
        let (x, y) = (xs.at(i), ys.at(i));
        if !x.is_finite() || !y.is_finite() {
            return false;
        }
        let (gx, gy) = ((x / cell).floor(), (y / cell).floor());
        if gx.abs() >= 4.0e18 || gy.abs() >= 4.0e18 {
            return false;
        }
        buckets.entry((gy as i64, gx as i64)).or_default().push(i);
    }
    let count = positions.len() / 3;
    let vertex = |t: i64| -> Option<(f64, f64, f64)> {
        if t < 0 || t as usize >= count {
            return None;
        }
        let k = t as usize * 3;
        let v = (positions.at(k), positions.at(k + 1), positions.at(k + 2));
        (v.0.is_finite() && v.1.is_finite() && v.2.is_finite()).then_some(v)
    };
    let mut idx: Vec<usize> = Vec::new();
    for tri in triangles.as_chunks::<3>().0 {
        let (Some(a), Some(b), Some(c)) = (vertex(tri[0]), vertex(tri[1]), vertex(tri[2])) else {
            return false;
        };
        let (x0, y0, z0) = a;
        let (x1, y1, z1) = b;
        let (x2, y2, z2) = c;
        // lo / hi of the box: np.minimum / np.maximum of three finite values.
        let lo_x = x0.min(x1).min(x2);
        let lo_y = y0.min(y1).min(y2);
        let hi_x = x0.max(x1).max(x2);
        let hi_y = y0.max(y1).max(y2);
        idx.clear();
        let (r0, r1) = ((lo_y / cell).floor() as i64, (hi_y / cell).floor() as i64);
        let (q0, q1) = ((lo_x / cell).floor() as i64, (hi_x / cell).floor() as i64);
        for r in r0..=r1 {
            for q in q0..=q1 {
                if let Some(rows) = buckets.get(&(r, q)) {
                    idx.extend_from_slice(rows);
                }
            }
        }
        if idx.is_empty() {
            continue;
        }
        let den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2);
        if den.abs() < 1e-12 {
            continue;
        }
        for &i in &idx {
            let (px, py) = (xs.at(i), ys.at(i));
            let w0 = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) / den;
            let w1 = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) / den;
            let w2 = 1.0 - w0 - w1;
            if !(w0 >= -1e-9 && w1 >= -1e-9 && w2 >= -1e-9) {
                continue;
            }
            let z = w0 * z0 + w1 * z1 + w2 * z2;
            let cur = out[i];
            // np.where(isnan(cur), z, np.maximum(cur, z)) (or np.minimum): NaN z wins.
            out[i] = if cur.is_nan() || z.is_nan() {
                z
            } else if take_max {
                // np.maximum(cur, z): cur only when strictly larger
                if cur > z { cur } else { z }
            } else if cur < z {
                cur
            } else {
                z
            };
        }
    }
    true
}

/// `np.maximum(a, b)`: NaN when either is NaN, otherwise `a` only when strictly larger.
fn np_max(a: f64, b: f64) -> f64 {
    if a.is_nan() || b.is_nan() {
        f64::NAN
    } else if a > b {
        a
    } else {
        b
    }
}

/// `surfaces.line_cells` for densified points: each point `(x, y)` with its line's
/// `radius` and `reach` marks the grid cells within `reach` cells of its own whose
/// square lies within `radius` of it, by the reference's expressions (`hypot` is the C
/// library's, as numpy's). `out` is (rows, cols) row-major. Returns false for input it
/// does not take (a value that is not finite, a negative reach).
#[allow(clippy::too_many_arguments)]
pub fn line_cells(
    points: &[f64],
    radius: &[f64],
    reach: &[i64],
    origin: (f64, f64),
    spacing: f64,
    rows: usize,
    cols: usize,
    out: &mut [bool],
) -> bool {
    let n = radius.len();
    if points.len() != 2 * n || reach.len() != n || out.len() != rows * cols {
        return false;
    }
    if !(origin.0.is_finite() && origin.1.is_finite() && spacing.is_finite()) {
        return false;
    }
    for i in 0..n {
        let (px, py, rad, k) = (points[2 * i], points[2 * i + 1], radius[i], reach[i]);
        if !(px.is_finite() && py.is_finite() && rad.is_finite()) || k < 0 {
            return false;
        }
        let fc = ((px - origin.0) / spacing).floor();
        let fr = ((py - origin.1) / spacing).floor();
        if !(fc.is_finite() && fr.is_finite()) || fc.abs() >= 4.0e18 || fr.abs() >= 4.0e18 {
            return false;
        }
        let (base_c, base_r) = (fc as i64, fr as i64);
        for dr in -k..=k {
            let r = base_r + dr;
            if r < 0 || r >= rows as i64 {
                continue;
            }
            let cy0 = origin.1 + r as f64 * spacing;
            let dy = np_max(np_max(cy0 - py, 0.0), py - (cy0 + spacing));
            for dc in -k..=k {
                let c = base_c + dc;
                if c < 0 || c >= cols as i64 {
                    continue;
                }
                let cx0 = origin.0 + c as f64 * spacing;
                let dx = np_max(np_max(cx0 - px, 0.0), px - (cx0 + spacing));
                if dx.hypot(dy) <= rad {
                    out[r as usize * cols + c as usize] = true;
                }
            }
        }
    }
    true
}

/// The segments of a `_propspace.SegmentIndex` on its grid of `cell_m` cells: rows
/// (ax, ay, bx, by, half) and, per cell (row, column), its segments.
pub struct SegmentGrid {
    pub segments: Vec<[f64; 5]>,
    pub cells: std::collections::HashMap<(i64, i64), Vec<usize>>,
    pub cell_m: f64,
    pub reach: f64,
}

impl SegmentGrid {
    /// `SegmentIndex.clearance(x, y) < margin` per point (`LineLayer.hits`): each point
    /// is measured against the segments of the cell of the first point (in index order)
    /// whose packed cell key it shares, as the reference groups them; the clearance is
    /// `np.minimum(min over the segments, reach)` and NaN never hits. None for input it
    /// does not take (a coordinate that is not finite or far outside any map).
    pub fn hits(&self, x: &[f64], y: &[f64], margin: f64) -> Option<Vec<bool>> {
        use std::collections::HashMap;
        if x.len() != y.len() {
            return None;
        }
        let mut first: HashMap<i64, (i64, i64)> = HashMap::new();
        let mut keys = Vec::with_capacity(x.len());
        for (&px, &py) in x.iter().zip(y) {
            if !px.is_finite() || !py.is_finite() {
                return None;
            }
            let (fr, fc) = ((py / self.cell_m).floor(), (px / self.cell_m).floor());
            if fr.abs() > 1.0e9 || fc.abs() > 1.0e9 {
                return None;
            }
            let (r, c) = (fr as i64, fc as i64);
            let key = r * 1_000_003 + c;
            first.entry(key).or_insert((r, c));
            keys.push(key);
        }
        let mut out = Vec::with_capacity(x.len());
        for (i, key) in keys.iter().enumerate() {
            let cell = first[key];
            let mut clear = self.reach;
            if let Some(segs) = self.cells.get(&cell).filter(|s| !s.is_empty()) {
                let (qx, qy) = (x[i], y[i]);
                let mut low = f64::INFINITY;
                for &k in segs {
                    let [ax, ay, bx, by, half] = self.segments[k];
                    let dx = bx - ax;
                    let dy = by - ay;
                    let dd = np_max(dx * dx + dy * dy, 1e-12);
                    let t = clip(((qx - ax) * dx + (qy - ay) * dy) / dd, 0.0, 1.0);
                    let dist = (qx - (ax + t * dx)).hypot(qy - (ay + t * dy)) - half;
                    // The row minimum: NaN wins; which zero of a tie is kept does not
                    // change the comparison below.
                    low = if low.is_nan() || dist.is_nan() {
                        f64::NAN
                    } else if dist < low {
                        dist
                    } else {
                        low
                    };
                }
                // np.minimum(low, reach)
                clear = if low.is_nan() || low < self.reach {
                    low
                } else {
                    self.reach
                };
            }
            out.push(clear < margin);
        }
        Some(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn samples_a_plane_exactly() {
        // z = 2x + 3y on a 3 x 4 grid of spacing 1: every triangle holds the plane.
        let mut h = Vec::new();
        for r in 0..3 {
            for c in 0..4 {
                h.push(2.0 * c as f64 + 3.0 * r as f64);
            }
        }
        let grid = Grid {
            heights: &h[..],
            rows: 3,
            cols: 4,
            x0: 0.0,
            y0: 0.0,
            spacing: 1.0,
        };
        let x = [0.5, 2.25, 3.0, -5.0];
        let y = [0.25, 1.75, 2.0, 0.0];
        let mut out = [0.0; 4];
        assert!(sample_triangles(&grid, &x[..], &y[..], &mut out));
        assert_eq!(out, [1.75, 9.75, 12.0, 0.0]);
        let bad = [f64::NAN];
        let mut one = [0.0];
        assert!(!sample_triangles(&grid, &bad[..], &bad[..], &mut one));
    }

    #[test]
    fn top_takes_the_highest_covering_triangle() {
        // Two triangles over the unit square's lower half, at heights 1 and 2.
        let tris: Vec<f64> = vec![
            0.0, 0.0, 1.0, 1.0, 0.0, 1.0, 1.0, 1.0, 1.0, //
            0.0, 0.0, 2.0, 1.0, 0.0, 2.0, 1.0, 1.0, 2.0,
        ];
        let keys: Vec<i64> = vec![0, 0];
        let owner: Vec<i64> = vec![0, 1];
        let s = Sampler {
            tris: &tris[..],
            keys: &keys[..],
            owner: &owner[..],
            bin_m: 4.0,
            x0: 0.0,
            y0: 0.0,
            cols: 1,
        };
        let x = [0.75, 0.25, 9.0];
        let y = [0.25, 0.75, 0.0];
        let mut out = [0.0; 3];
        assert!(surface_top::<_, _, _, _, _, [f64]>(
            &s,
            &x[..],
            &y[..],
            None,
            &mut out
        ));
        assert_eq!(out[0], 2.0);
        assert!(out[1].is_nan() && out[2].is_nan());
        let cap = [1.5];
        assert!(surface_top(&s, &x[..], &y[..], Some(&cap[..]), &mut out));
        assert_eq!(out[0], 1.0);
    }
}
