//! The water cover's two inner loops (`saearth.generate.water`, the reference): the
//! lowest terrain-mesh height over each lattice cell of a block (`_cell_min_rows`, with
//! `_roadsink.min_along`, `line_hits` and `_roadgrade.sample_triangles` inside it), and
//! the greedy rectangle cover of one boolean window (`_greedy` with `_grow`).
//!
//! The greedy is integer and boolean work, so it ports exactly. The cell minimum keeps
//! the reference's double operations in its order: the lattice and grid coordinates
//! from the same integers, every crossing parameter and point from the same quotient,
//! product and sum, each sample by `terrain::sample_triangles`, and every minimum as
//! `np.minimum` takes it (NaN wins; on a tie the second value), visited in the order
//! numpy's `minimum.at` visits it.

use crate::terrain::{self, Grid};

/// `np.minimum(a, b)`: NaN when either is NaN, otherwise `a` only when strictly smaller.
fn np_min(a: f64, b: f64) -> f64 {
    if a.is_nan() {
        a
    } else if b.is_nan() || a >= b {
        b
    } else {
        a
    }
}

/// The lattice of the water cover: cell `k` starts at `lo + k * m`.
#[derive(Clone, Copy)]
pub struct Lattice {
    pub lo: f64,
    pub m: f64,
}

/// One terrain sample (the reference's `sample_triangles` of one point).
fn sample(grid: &Grid<'_, [f64]>, x: f64, y: f64) -> Option<f64> {
    let mut out = [0.0];
    terrain::sample_triangles(grid, &[x][..], &[y][..], &mut out).then_some(out[0])
}

/// `np.clip(t, 0.0, 1.0)` for a crossing parameter.
fn clip01(t: f64) -> f64 {
    let t = if t < 0.0 { 0.0 } else { t };
    if t > 1.0 { 1.0 } else { t }
}

/// `min_along` of one segment p -> q: the lower end, then every crossing with the
/// grid lines (x, then y) and the cell diagonals, each family in rising order.
fn min_along(grid: &Grid<'_, [f64]>, p: (f64, f64), q: (f64, f64)) -> Option<f64> {
    let mut lo = np_min(sample(grid, p.0, p.1)?, sample(grid, q.0, q.1)?);
    let s = grid.spacing;
    let families = [
        ((p.0 - grid.x0) / s, (q.0 - grid.x0) / s),
        ((p.1 - grid.y0) / s, (q.1 - grid.y0) / s),
        (
            ((p.0 - grid.x0) - (p.1 - grid.y0)) / s,
            ((q.0 - grid.x0) - (q.1 - grid.y0)) / s,
        ),
    ];
    for (fp, fq) in families {
        if fq == fp {
            continue; // not moving across this family
        }
        let first = np_min(fp, fq).ceil();
        let last = if fp > fq { fp } else { fq }.floor();
        if !first.is_finite() || !last.is_finite() {
            return None;
        }
        let (first, last) = (first as i64, last as i64);
        for k in first..=last {
            let t = clip01((k as f64 - fp) / (fq - fp));
            let x = p.0 + t * (q.0 - p.0);
            let y = p.1 + t * (q.1 - p.1);
            lo = np_min(lo, sample(grid, x, y)?);
        }
    }
    Some(lo)
}

/// `_cell_min_rows(h, spec, lat, r0, c0, rows, cols)`: (rows, cols) row-major, or None
/// for input the reference must handle (non-finite coordinates, a grid under 2 x 2).
pub fn cell_min_rows(
    grid: &Grid<'_, [f64]>,
    lat: Lattice,
    r0: i64,
    c0: i64,
    rows: usize,
    cols: usize,
) -> Option<Vec<f64>> {
    if grid.rows < 2 || grid.cols < 2 || grid.heights.len() != grid.rows * grid.cols {
        return None;
    }
    let xs: Vec<f64> = (0..=cols as i64)
        .map(|k| lat.lo + (c0 + k) as f64 * lat.m)
        .collect();
    let ys: Vec<f64> = (0..=rows as i64)
        .map(|k| lat.lo + (r0 + k) as f64 * lat.m)
        .collect();
    // horiz: (rows + 1, cols), from (xs[j], ys[i]) to (xs[j + 1], ys[i]).
    let mut horiz = vec![0.0; (rows + 1) * cols];
    for i in 0..=rows {
        for j in 0..cols {
            horiz[i * cols + j] = min_along(grid, (xs[j], ys[i]), (xs[j + 1], ys[i]))?;
        }
    }
    // vert: (rows, cols + 1), from (xs[j], ys[i]) to (xs[j], ys[i + 1]).
    let mut vert = vec![0.0; rows * (cols + 1)];
    for i in 0..rows {
        for j in 0..=cols {
            vert[i * (cols + 1) + j] = min_along(grid, (xs[j], ys[i]), (xs[j], ys[i + 1]))?;
        }
    }
    let mut out = vec![0.0; rows * cols];
    for i in 0..rows {
        for j in 0..cols {
            let a = np_min(horiz[i * cols + j], horiz[(i + 1) * cols + j]);
            let b = np_min(vert[i * (cols + 1) + j], vert[i * (cols + 1) + j + 1]);
            out[i * cols + j] = np_min(a, b);
        }
    }
    // Grid vertices inside the block, row by row of the grid, onto their cells.
    if rows == 0 || cols == 0 {
        return Some(out);
    }
    let s = grid.spacing;
    let (x_lo, x_hi) = (xs[0], xs[cols]);
    let (y_lo, y_hi) = (ys[0], ys[rows]);
    let gc_lo = (((x_lo - grid.x0) / s).ceil() as i64).max(0);
    let gc_hi = (((x_hi - grid.x0) / s).floor() as i64).min(grid.cols as i64 - 1);
    let gr_lo = (((y_lo - grid.y0) / s).ceil() as i64).max(0);
    let gr_hi = (((y_hi - grid.y0) / s).floor() as i64).min(grid.rows as i64 - 1);
    for vr in gr_lo..=gr_hi {
        let vy = grid.y0 + vr as f64 * s;
        let rr = (((vy - lat.lo) / lat.m).floor() as i64 - r0).clamp(0, rows as i64 - 1);
        for vc in gc_lo..=gc_hi {
            let vx = grid.x0 + vc as f64 * s;
            let cc = (((vx - lat.lo) / lat.m).floor() as i64 - c0).clamp(0, cols as i64 - 1);
            let at = rr as usize * cols + cc as usize;
            let h = grid.heights[vr as usize * grid.cols + vc as usize];
            out[at] = np_min(out[at], h);
        }
    }
    Some(out)
}

/// The four side orders `_grow` tries, as in `water._ORDERS`.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Side {
    Right,
    Up,
    Left,
    Down,
}

const ORDERS: [[Side; 4]; 4] = [
    [Side::Right, Side::Up, Side::Left, Side::Down],
    [Side::Up, Side::Right, Side::Down, Side::Left],
    [Side::Left, Side::Down, Side::Right, Side::Up],
    [Side::Down, Side::Left, Side::Up, Side::Right],
];

/// A boolean window, row-major.
struct Window {
    rows: usize,
    cols: usize,
    cells: Vec<bool>,
}

impl Window {
    fn at(&self, r: usize, c: usize) -> bool {
        self.cells[r * self.cols + c]
    }
    fn column_all(&self, c: usize, r0: usize, r1: usize) -> bool {
        (r0..r1).all(|r| self.at(r, c))
    }
    fn column_any(&self, c: usize, r0: usize, r1: usize) -> bool {
        (r0..r1).any(|r| self.at(r, c))
    }
    fn row_all(&self, r: usize, c0: usize, c1: usize) -> bool {
        (c0..c1).all(|c| self.at(r, c))
    }
    fn row_any(&self, r: usize, c0: usize, c1: usize) -> bool {
        (c0..c1).any(|c| self.at(r, c))
    }
    fn clear(&mut self, (r0, r1, c0, c1): Box4) {
        for r in r0..r1 {
            self.cells[r * self.cols + c0..r * self.cols + c1].fill(false);
        }
    }
    fn count(&self, (r0, r1, c0, c1): Box4) -> usize {
        (r0..r1)
            .map(|r| {
                self.cells[r * self.cols + c0..r * self.cols + c1]
                    .iter()
                    .filter(|v| **v)
                    .count()
            })
            .sum()
    }
}

/// (r0, r1, c0, c1): rows r0..r1 and columns c0..c1, half-open.
pub type Box4 = (usize, usize, usize, usize);

/// `_grow`: grow from the seed one side at a time in `order` until no side grows, each
/// side over the run of wholly free strips, up to the last strip holding a cell to do.
fn grow(seed: (usize, usize), free: &Window, todo: &Window, order: &[Side; 4]) -> Box4 {
    let (mut r0, mut c0) = seed;
    let (mut r1, mut c1) = (r0 + 1, c0 + 1);
    let (rows, cols) = (free.rows, free.cols);
    let mut grew = true;
    while grew {
        grew = false;
        for side in order {
            match side {
                Side::Right if c1 < cols => {
                    let run = (c1..cols)
                        .take_while(|&c| free.column_all(c, r0, r1))
                        .count();
                    if let Some(last) = (0..run).rev().find(|&k| todo.column_any(c1 + k, r0, r1)) {
                        c1 += last + 1;
                        grew = true;
                    }
                }
                Side::Left if c0 > 0 => {
                    let run = (0..c0)
                        .rev()
                        .take_while(|&c| free.column_all(c, r0, r1))
                        .count();
                    if let Some(last) = (0..run)
                        .rev()
                        .find(|&k| todo.column_any(c0 - 1 - k, r0, r1))
                    {
                        c0 -= last + 1;
                        grew = true;
                    }
                }
                Side::Up if r1 < rows => {
                    let run = (r1..rows).take_while(|&r| free.row_all(r, c0, c1)).count();
                    if let Some(last) = (0..run).rev().find(|&k| todo.row_any(r1 + k, c0, c1)) {
                        r1 += last + 1;
                        grew = true;
                    }
                }
                Side::Down if r0 > 0 => {
                    let run = (0..r0)
                        .rev()
                        .take_while(|&r| free.row_all(r, c0, c1))
                        .count();
                    if let Some(last) = (0..run).rev().find(|&k| todo.row_any(r0 - 1 - k, c0, c1)) {
                        r0 -= last + 1;
                        grew = true;
                    }
                }
                _ => {}
            }
        }
    }
    (r0, r1, c0, c1)
}

/// `_greedy(todo, free, reject_small, min_cells, min_side)` on (rows, cols) windows:
/// seed at the first cell to do (row-major), grow in the four orders, keep the first
/// one covering most; a small one is cleared from the cells to do but not kept when
/// `reject_small`.
pub fn greedy(
    rows: usize,
    cols: usize,
    todo: Vec<bool>,
    free: Vec<bool>,
    reject_small: bool,
    min_cells: f64,
    min_side: i64,
) -> Option<Vec<Box4>> {
    if todo.len() != rows * cols || free.len() != rows * cols {
        return None;
    }
    let mut todo = Window {
        rows,
        cols,
        cells: todo,
    };
    let mut free = Window {
        rows,
        cols,
        cells: free,
    };
    let mut out = Vec::new();
    let mut from = 0usize; // no cell to do before this one (cells are only cleared)
    while let Some(first) = todo.cells[from..].iter().position(|v| *v) {
        let flat = from + first;
        from = flat;
        let seed = (flat / cols, flat % cols);
        let mut best: Option<Box4> = None;
        let mut best_gain: i64 = -1;
        for order in &ORDERS {
            let b = grow(seed, &free, &todo, order);
            let gain = todo.count(b) as i64;
            if gain > best_gain {
                best = Some(b);
                best_gain = gain;
            }
        }
        let b = best?;
        todo.clear(b);
        let (h, w) = (b.1 - b.0, b.3 - b.2);
        if reject_small && (((h * w) as f64) < min_cells || (h.min(w) as i64) < min_side) {
            continue;
        }
        free.clear(b);
        out.push(b);
    }
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn greedy_covers_two_blocks() {
        // Two 2 x 2 blocks to do in a 4 x 6 window, all free.
        let rows = 4;
        let cols = 6;
        let mut todo = vec![false; rows * cols];
        for (r, c) in [
            (0, 0),
            (0, 1),
            (1, 0),
            (1, 1),
            (2, 4),
            (2, 5),
            (3, 4),
            (3, 5),
        ] {
            todo[r * cols + c] = true;
        }
        let free = vec![true; rows * cols];
        let boxes = greedy(rows, cols, todo.clone(), free.clone(), false, 0.0, 0).unwrap();
        assert!(!boxes.is_empty());
        let mut seen = vec![false; rows * cols];
        for (r0, r1, c0, c1) in &boxes {
            for r in *r0..*r1 {
                for c in *c0..*c1 {
                    seen[r * cols + c] = true;
                }
            }
        }
        assert!(todo.iter().zip(&seen).all(|(t, s)| !t || *s));
        // Every box too small: none kept.
        assert!(
            greedy(rows, cols, todo, free, true, 100.0, 1)
                .unwrap()
                .is_empty()
        );
    }

    #[test]
    fn cell_min_of_a_plane() {
        // z = x on a 3 x 3 grid of spacing 10: a cell's lowest point is its west edge.
        let h: Vec<f64> = (0..9).map(|k| (k % 3) as f64 * 10.0).collect();
        let grid = Grid {
            heights: &h[..],
            rows: 3,
            cols: 3,
            x0: 0.0,
            y0: 0.0,
            spacing: 10.0,
        };
        let lat = Lattice { lo: 0.0, m: 2.0 };
        let out = cell_min_rows(&grid, lat, 0, 0, 2, 3).unwrap();
        assert_eq!(out, vec![0.0, 2.0, 4.0, 0.0, 2.0, 4.0]);
    }
}
