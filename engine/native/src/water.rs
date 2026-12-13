//! The core of the water trap check (`saearth.generate.waterexit._trap_core_py`, the
//! reference): from the sampled ground on the water lattice to the swimming water, the
//! ways out, the swim distances, the water bodies and the trapped stretches.
//!
//! Every step is a comparison, an addition or subtraction of the same two doubles as
//! numpy's, integer counting or a breadth-first walk, so the results are the
//! reference's exactly: distances are `steps as f64 * m` as numpy's `steps * m`, labels
//! are numbered in row-major order of their first cell as `_label`'s are, and maxima
//! propagate NaN as `np.maximum` does. Single-threaded: one pass over a lattice of
//! millions of cells takes tens of milliseconds, and nothing depends on thread order.

use std::collections::VecDeque;

/// The inputs, all row-major over `rows * cols` cells.
pub struct TrapInput<'a> {
    pub rows: usize,
    pub cols: usize,
    /// Water level per cell (NaN: no water).
    pub level: &'a [f64],
    /// Ground per cell (inf where not sampled).
    pub g: &'a [f64],
    /// Slope in degrees per cell (90 where not sampled).
    pub slope: &'a [f64],
    /// Highest wall top per cell; None: no walls (every top -inf).
    pub tops: Option<&'a [f64]>,
    /// Rows and columns at the map's edge; None: no edge.
    pub edge: Option<(&'a [bool], &'a [bool])>,
    pub m: f64,
    pub climb_m: f64,
    pub walk_deg: f64,
    pub reach_m: f64,
    pub wade_m: f64,
}

/// A connected stretch of trapped shore: the body of its first cell, its first cell
/// (flat index), its cell count, its shore edges and its cell furthest from a way out
/// (the first in row-major order among equals).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GroupRow {
    pub body: usize,
    pub first: usize,
    pub cells: usize,
    pub shore: u64,
    pub deepest: usize,
}

pub struct TrapOutput {
    pub swim: Vec<bool>,
    pub exits: Vec<bool>,
    /// Swim distance to the nearest way out (inf: none; NaN: not swimming water).
    pub dist: Vec<f64>,
    pub swim_cells: u64,
    pub shore_edges: u64,
    pub exit_edges: u64,
    pub trapped_cells: u64,
    pub trapped_shore: u64,
    pub far_cells: u64,
    pub bodies: usize,
    pub bodies_without_exit: usize,
    pub groups: Vec<GroupRow>,
}

#[derive(Debug, PartialEq, Eq)]
pub struct Error(pub String);

/// `np.maximum` of two doubles: NaN if either is.
fn np_maximum(a: f64, b: f64) -> f64 {
    if a.is_nan() {
        a
    } else if b.is_nan() || b > a {
        b
    } else {
        a
    }
}

/// The 4-neighbour steps in the reference's order: (row, col) offsets.
const STEPS: [(isize, isize); 4] = [(0, 1), (0, -1), (1, 0), (-1, 0)];

fn neighbour(r: usize, c: usize, dr: isize, dc: isize, rows: usize, cols: usize) -> Option<usize> {
    let rr = r.checked_add_signed(dr)?;
    let cc = c.checked_add_signed(dc)?;
    (rr < rows && cc < cols).then_some(rr * cols + cc)
}

pub fn trap_core(inp: &TrapInput<'_>) -> Result<TrapOutput, Error> {
    let (rows, cols) = (inp.rows, inp.cols);
    let n = rows
        .checked_mul(cols)
        .ok_or_else(|| Error("lattice too large".into()))?;
    for (name, len) in [
        ("level", inp.level.len()),
        ("g", inp.g.len()),
        ("slope", inp.slope.len()),
    ] {
        if len != n {
            return Err(Error(format!(
                "{name} has {len} cells, not {rows} x {cols}"
            )));
        }
    }
    if let Some(t) = inp.tops
        && t.len() != n
    {
        return Err(Error(format!(
            "tops has {} cells, not {rows} x {cols}",
            t.len()
        )));
    }
    if let Some((er, ec)) = inp.edge
        && (er.len() != rows || ec.len() != cols)
    {
        return Err(Error("edge rows or columns of the wrong length".into()));
    }
    let top = |k: usize| inp.tops.map_or(f64::NEG_INFINITY, |t| t[k]);
    let at_edge = |k: usize| {
        inp.edge
            .is_some_and(|(er, ec)| er[k / cols] || ec[k % cols])
    };

    // Wet: under a plane and below its level; swim: deeper than wading.
    let mut wet = vec![false; n];
    let mut swim = vec![false; n];
    let mut walkable = vec![false; n];
    for k in 0..n {
        let lv = inp.level[k];
        let w = lv.is_finite() && inp.g[k] < lv;
        wet[k] = w;
        swim[k] = w && inp.g[k] < lv - inp.wade_m;
        walkable[k] = inp.slope[k] <= inp.walk_deg;
    }

    // Ways out: from the water onto dry ground low enough, gentle enough, no wall.
    let mut exits = vec![false; n];
    let mut shore_edges = 0u64;
    let mut exit_edges = 0u64;
    let mut shore_cell = vec![0u8; n];
    for r in 0..rows {
        for c in 0..cols {
            let k = r * cols + c;
            let lv = if wet[k] { inp.level[k] } else { 0.0 };
            for &(dr, dc) in &STEPS {
                let nb = neighbour(r, c, dr, dc, rows, cols);
                // Outside the lattice: wet, swimming, no ground, not walkable, no wall.
                let (n_wet, n_swim, n_g, n_walk, n_top) = match nb {
                    Some(j) => (wet[j], swim[j], inp.g[j], walkable[j], top(j)),
                    None => (true, true, f64::INFINITY, false, f64::NEG_INFINITY),
                };
                let ok = wet[k]
                    && !n_wet
                    && n_g <= lv + inp.climb_m
                    && n_walk
                    && np_maximum(top(k), n_top) <= lv + inp.climb_m;
                if swim[k] && !n_swim {
                    shore_edges += 1;
                    shore_cell[k] += 1;
                }
                if ok {
                    exit_edges += 1;
                    exits[k] = true;
                }
            }
        }
    }
    if inp.edge.is_some() {
        for (k, e) in exits.iter_mut().enumerate() {
            if at_edge(k) {
                *e = false;
            }
        }
    }

    // Multi-source breadth-first steps from the ways out through the water.
    let mut steps = vec![u32::MAX; n];
    let mut queue = VecDeque::new();
    for (k, &e) in exits.iter().enumerate() {
        if e {
            steps[k] = 0;
            queue.push_back(k);
        }
    }
    while let Some(k) = queue.pop_front() {
        let (r, c) = (k / cols, k % cols);
        let s = steps[k] + 1;
        for &(dr, dc) in &STEPS {
            if let Some(j) = neighbour(r, c, dr, dc, rows, cols)
                && wet[j]
                && steps[j] == u32::MAX
            {
                steps[j] = s;
                queue.push_back(j);
            }
        }
    }
    let dist: Vec<f64> = (0..n)
        .map(|k| {
            if !swim[k] {
                f64::NAN
            } else if steps[k] == u32::MAX {
                f64::INFINITY
            } else {
                f64::from(steps[k]) * inp.m
            }
        })
        .collect();

    // Shore cells (not at the edge) further than the reach from a way out.
    let mut trapped = vec![false; n];
    let mut trapped_cells = 0u64;
    let mut trapped_shore = 0u64;
    let mut far_cells = 0u64;
    let mut swim_cells = 0u64;
    for k in 0..n {
        if inp.edge.is_some() && at_edge(k) {
            shore_cell[k] = 0;
        }
        let near = dist[k] <= inp.reach_m;
        if swim[k] {
            swim_cells += 1;
            if !near {
                far_cells += 1;
            }
        }
        if shore_cell[k] > 0 && !near {
            trapped[k] = true;
            trapped_cells += 1;
            trapped_shore += u64::from(shore_cell[k]);
        }
    }

    let (bodies, n_bodies) = label(&swim, rows, cols, false);
    let mut reached = vec![false; n_bodies];
    for k in 0..n {
        if bodies[k] != NONE && dist[k].is_finite() {
            reached[bodies[k]] = true;
        }
    }
    let bodies_without_exit = reached.iter().filter(|&&x| !x).count();

    let (groups_lab, n_groups) = label(&trapped, rows, cols, true);
    let mut groups: Vec<Option<GroupRow>> = vec![None; n_groups];
    let mut best = vec![0f64; n_groups];
    for k in 0..n {
        let g = groups_lab[k];
        if g == NONE {
            continue;
        }
        // `np.nan_to_num(dist, nan=-1.0, posinf=1e12)`; the first maximum wins.
        let d = dist[k];
        let v = if d.is_nan() {
            -1.0
        } else if d == f64::INFINITY {
            1e12
        } else if d == f64::NEG_INFINITY {
            -f64::MAX
        } else {
            d
        };
        match &mut groups[g] {
            None => {
                groups[g] = Some(GroupRow {
                    body: bodies[k],
                    first: k,
                    cells: 1,
                    shore: u64::from(shore_cell[k]),
                    deepest: k,
                });
                best[g] = v;
            }
            Some(row) => {
                row.cells += 1;
                row.shore += u64::from(shore_cell[k]);
                if v > best[g] {
                    best[g] = v;
                    row.deepest = k;
                }
            }
        }
    }
    let groups = groups
        .into_iter()
        .map(|g| g.ok_or_else(|| Error("a label without cells".into())))
        .collect::<Result<Vec<_>, _>>()?;

    Ok(TrapOutput {
        swim,
        exits,
        dist,
        swim_cells,
        shore_edges,
        exit_edges,
        trapped_cells,
        trapped_shore,
        far_cells,
        bodies: n_bodies,
        bodies_without_exit,
        groups,
    })
}

const NONE: usize = usize::MAX;

/// 4- (or 8-) connected components of `mask`, numbered in row-major order of their first
/// cell (as a flood fill started at each unlabelled cell in row-major order); NONE
/// outside.
pub fn label(mask: &[bool], rows: usize, cols: usize, diagonal: bool) -> (Vec<usize>, usize) {
    const STEPS8: [(isize, isize); 8] = [
        (0, 1),
        (0, -1),
        (1, 0),
        (-1, 0),
        (1, 1),
        (1, -1),
        (-1, 1),
        (-1, -1),
    ];
    let steps: &[(isize, isize)] = if diagonal { &STEPS8 } else { &STEPS };
    let mut lab = vec![NONE; mask.len()];
    let mut count = 0usize;
    let mut stack = Vec::new();
    for start in 0..mask.len() {
        if !mask[start] || lab[start] != NONE {
            continue;
        }
        lab[start] = count;
        stack.push(start);
        while let Some(k) = stack.pop() {
            let (r, c) = (k / cols, k % cols);
            for &(dr, dc) in steps {
                if let Some(j) = neighbour(r, c, dr, dc, rows, cols)
                    && mask[j]
                    && lab[j] == NONE
                {
                    lab[j] = count;
                    stack.push(j);
                }
            }
        }
        count += 1;
    }
    (lab, count)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn labels_number_components_by_first_cell() {
        // Two components; the one whose first cell comes first is 0. A diagonal joins
        // them only with 8-connectivity.
        let mask = [
            false, true, false, false, //
            true, false, false, true, //
            false, false, true, true, //
        ];
        let (lab, n) = label(&mask, 3, 4, false);
        assert_eq!(n, 3);
        assert_eq!(lab[1], 0);
        assert_eq!(lab[4], 1);
        assert_eq!(lab[7], 2);
        assert_eq!(lab[10], 2);
        assert_eq!(lab[11], 2);
        let (lab8, n8) = label(&mask, 3, 4, true);
        assert_eq!(n8, 2);
        assert_eq!(lab8[4], 0);
        assert_eq!(lab8[10], 1);
    }

    #[test]
    fn a_pool_without_a_bank_is_trapped() {
        // A 5 x 5 lattice of deep water with a 3 x 3 dry centre too high to climb.
        let (rows, cols) = (5, 5);
        let level = vec![10.0; 25];
        let mut g = vec![0.0; 25];
        for r in 1..4 {
            for c in 1..4 {
                g[r * cols + c] = 20.0;
            }
        }
        let slope = vec![0.0; 25];
        let out = trap_core(&TrapInput {
            rows,
            cols,
            level: &level,
            g: &g,
            slope: &slope,
            tops: None,
            edge: None,
            m: 2.0,
            climb_m: 1.0,
            walk_deg: 35.0,
            reach_m: 50.0,
            wade_m: 0.9,
        })
        .expect("valid input");
        assert_eq!(out.swim_cells, 16);
        assert_eq!(out.exit_edges, 0);
        assert_eq!(out.bodies, 1);
        assert_eq!(out.bodies_without_exit, 1);
        assert_eq!(out.trapped_cells, 12);
        assert_eq!(out.groups.len(), 1);
        assert!(out.dist[0].is_infinite());
        assert!(out.dist[12].is_nan());
    }

    #[test]
    fn maximum_propagates_nan() {
        assert!(np_maximum(f64::NAN, 1.0).is_nan());
        assert!(np_maximum(1.0, f64::NAN).is_nan());
        assert_eq!(np_maximum(f64::NEG_INFINITY, 2.0), 2.0);
    }
}
