//! The water functions of the Python module `saearth_native`: thin wrappers around
//! `water.rs` (argument conversion, the GIL released around the work, errors as
//! `ValueError`). Versioned on their own (`WATER_API_VERSION`), so a change here does
//! not turn off the texture encoder in older Python sources, nor the other way round.

use pyo3::buffer::PyBuffer;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyByteArray;

use crate::water::{self, TrapInput};

/// Bumped whenever the output of a function here changes; the Python side
/// (`saearth.generate._water_native`) uses them only when this matches.
const WATER_API_VERSION: u32 = 1;

fn floats(py: Python<'_>, a: &Bound<'_, PyAny>) -> PyResult<Vec<f64>> {
    PyBuffer::<f64>::get(a)?.to_vec(py)
}

fn flags(py: Python<'_>, a: &Bound<'_, PyAny>) -> PyResult<Vec<bool>> {
    Ok(PyBuffer::<u8>::get(a)?
        .to_vec(py)?
        .into_iter()
        .map(|v| v != 0)
        .collect())
}

type Counts = (u64, u64, u64, u64, u64, u64, usize, usize);
type Row = (usize, usize, usize, u64, usize);
type CoreOut<'py> = (
    Bound<'py, PyByteArray>,
    Bound<'py, PyByteArray>,
    Bound<'py, PyByteArray>,
    Counts,
    Vec<Row>,
);

/// trap_core(rows, cols, level, g, slope, tops, edge_rows, edge_cols, m, climb_m,
/// walk_deg, reach_m, wade_m) -> (swim, exits, dist, counts, groups)
///
/// Arrays are C-contiguous buffers: level, g, slope, tops (or None) of float64 per
/// cell; edge_rows, edge_cols (or None) of uint8. swim and exits come back as one byte
/// per cell, dist as native float64 per cell; counts are (swimming cells, shore edges,
/// exit edges, trapped cells, trapped shore edges, far cells, bodies, bodies without a
/// way out); groups as (body, first cell, cells, shore edges, deepest cell).
#[pyfunction]
#[allow(clippy::too_many_arguments)]
#[pyo3(signature = (rows, cols, level, g, slope, tops, edge_rows, edge_cols, m, climb_m, walk_deg, reach_m, wade_m))]
fn trap_core<'py>(
    py: Python<'py>,
    rows: usize,
    cols: usize,
    level: &Bound<'py, PyAny>,
    g: &Bound<'py, PyAny>,
    slope: &Bound<'py, PyAny>,
    tops: Option<&Bound<'py, PyAny>>,
    edge_rows: Option<&Bound<'py, PyAny>>,
    edge_cols: Option<&Bound<'py, PyAny>>,
    m: f64,
    climb_m: f64,
    walk_deg: f64,
    reach_m: f64,
    wade_m: f64,
) -> PyResult<CoreOut<'py>> {
    let level = floats(py, level)?;
    let g = floats(py, g)?;
    let slope = floats(py, slope)?;
    let tops = tops.map(|t| floats(py, t)).transpose()?;
    let edge = match (edge_rows, edge_cols) {
        (Some(r), Some(c)) => Some((flags(py, r)?, flags(py, c)?)),
        (None, None) => None,
        _ => {
            return Err(PyValueError::new_err(
                "give both edge_rows and edge_cols or neither",
            ));
        }
    };
    let out = py
        .detach(|| {
            water::trap_core(&TrapInput {
                rows,
                cols,
                level: &level,
                g: &g,
                slope: &slope,
                tops: tops.as_deref(),
                edge: edge.as_ref().map(|(r, c)| (r.as_slice(), c.as_slice())),
                m,
                climb_m,
                walk_deg,
                reach_m,
                wade_m,
            })
        })
        .map_err(|e| PyValueError::new_err(e.0))?;
    let mask = |v: &[bool]| {
        PyByteArray::new_with(py, v.len(), |b: &mut [u8]| {
            for (d, &s) in b.iter_mut().zip(v) {
                *d = u8::from(s);
            }
            Ok(())
        })
    };
    let swim = mask(&out.swim)?;
    let exits = mask(&out.exits)?;
    let dist = PyByteArray::new_with(py, out.dist.len() * 8, |b: &mut [u8]| {
        for (d, s) in b.as_chunks_mut::<8>().0.iter_mut().zip(&out.dist) {
            d.copy_from_slice(&s.to_ne_bytes());
        }
        Ok(())
    })?;
    let counts = (
        out.swim_cells,
        out.shore_edges,
        out.exit_edges,
        out.trapped_cells,
        out.trapped_shore,
        out.far_cells,
        out.bodies,
        out.bodies_without_exit,
    );
    let groups = out
        .groups
        .iter()
        .map(|r| (r.body, r.first, r.cells, r.shore, r.deepest))
        .collect();
    Ok((swim, exits, dist, counts, groups))
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("WATER_API_VERSION", WATER_API_VERSION)?;
    m.add_function(wrap_pyfunction!(trap_core, m)?)?;
    Ok(())
}
