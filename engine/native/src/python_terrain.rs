//! The terrain and water-cover functions of the Python module `saearth_native`: thin
//! wrappers around `terrain.rs` and `cover.rs` (argument conversion, errors as
//! `ValueError`). Arrays come in through the buffer protocol and are copied; a
//! function that does not take its input returns None, and the caller then uses the
//! Python reference. Versioned on their own (`TERRAIN_API_VERSION`).

use pyo3::buffer::{Element, PyBuffer};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyByteArray;

use crate::cover::{self, Lattice};
use crate::terrain::{self, Grid, Sampler};

/// Bumped whenever the output of a function here changes; the Python side
/// (`saearth.generate._terrain_native`) uses them only when this matches.
const TERRAIN_API_VERSION: u32 = 1;

fn copy<T: Element + Copy>(py: Python<'_>, obj: &Bound<'_, PyAny>) -> PyResult<Vec<T>> {
    PyBuffer::<T>::get(obj)?.to_vec(py)
}

fn doubles<'py>(py: Python<'py>, values: &[f64]) -> Bound<'py, PyByteArray> {
    let mut raw = Vec::with_capacity(values.len() * 8);
    for v in values {
        raw.extend_from_slice(&v.to_ne_bytes());
    }
    PyByteArray::new(py, &raw)
}

/// The bins of a `roadride.SurfaceSampler`, copied once: (n, 3, 3) triangles as float64,
/// the sorted bin keys and their triangles as int64.
#[pyclass(frozen, module = "saearth_native")]
struct SurfaceIndex {
    tris: Vec<f64>,
    keys: Vec<i64>,
    owner: Vec<i64>,
    bin_m: f64,
    x0: f64,
    y0: f64,
    cols: i64,
}

#[pymethods]
impl SurfaceIndex {
    #[new]
    #[allow(clippy::too_many_arguments)]
    fn new(
        py: Python<'_>,
        tris: &Bound<'_, PyAny>,
        keys: &Bound<'_, PyAny>,
        owner: &Bound<'_, PyAny>,
        bin_m: f64,
        x0: f64,
        y0: f64,
        cols: i64,
    ) -> PyResult<Self> {
        let index = SurfaceIndex {
            tris: copy(py, tris)?,
            keys: copy(py, keys)?,
            owner: copy(py, owner)?,
            bin_m,
            x0,
            y0,
            cols,
        };
        if !index.tris.len().is_multiple_of(9) || index.keys.len() != index.owner.len() {
            return Err(PyValueError::new_err(
                "tris must be (n, 3, 3); keys and owner one length",
            ));
        }
        Ok(index)
    }

    /// top(x, y, below) -> bytearray of float64 per point, or None for input it does not
    /// take (the caller then uses the reference). x, y: float64 of one length; below:
    /// None, or float64 of that length or of one value.
    #[pyo3(signature = (x, y, below=None))]
    fn top<'py>(
        &self,
        py: Python<'py>,
        x: &Bound<'py, PyAny>,
        y: &Bound<'py, PyAny>,
        below: Option<&Bound<'py, PyAny>>,
    ) -> PyResult<Option<Bound<'py, PyByteArray>>> {
        let xs: Vec<f64> = copy(py, x)?;
        let ys: Vec<f64> = copy(py, y)?;
        let cap: Option<Vec<f64>> = below.map(|b| copy(py, b)).transpose()?;
        let sampler = Sampler {
            tris: &self.tris[..],
            keys: &self.keys[..],
            owner: &self.owner[..],
            bin_m: self.bin_m,
            x0: self.x0,
            y0: self.y0,
            cols: self.cols,
        };
        let mut out = vec![0.0; xs.len()];
        let done = terrain::surface_top(&sampler, &xs[..], &ys[..], cap.as_deref(), &mut out);
        Ok(done.then(|| doubles(py, &out)))
    }
}

/// cell_min_rows(h, grid_rows, grid_cols, x0, y0, spacing, lat_lo, lat_m, r0, c0, rows,
/// cols) -> bytearray of float64 (rows * cols), or None for input it does not take.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
#[pyo3(signature = (h, grid_rows, grid_cols, x0, y0, spacing, lat_lo, lat_m, r0, c0, rows, cols))]
fn cell_min_rows<'py>(
    py: Python<'py>,
    h: &Bound<'py, PyAny>,
    grid_rows: usize,
    grid_cols: usize,
    x0: f64,
    y0: f64,
    spacing: f64,
    lat_lo: f64,
    lat_m: f64,
    r0: i64,
    c0: i64,
    rows: usize,
    cols: usize,
) -> PyResult<Option<Bound<'py, PyByteArray>>> {
    let heights: Vec<f64> = copy(py, h)?;
    let grid = Grid {
        heights: &heights[..],
        rows: grid_rows,
        cols: grid_cols,
        x0,
        y0,
        spacing,
    };
    let lat = Lattice {
        lo: lat_lo,
        m: lat_m,
    };
    let out = py.detach(|| cover::cell_min_rows(&grid, lat, r0, c0, rows, cols));
    Ok(out.map(|values| doubles(py, &values)))
}

type Boxes = Vec<(usize, usize, usize, usize)>;

/// greedy_cover(rows, cols, todo, free, reject_small, min_cells, min_side) -> boxes
/// (r0, r1, c0, c1), or None for input it does not take. todo, free: one byte per cell.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
#[pyo3(signature = (rows, cols, todo, free, reject_small, min_cells, min_side))]
fn greedy_cover(
    py: Python<'_>,
    rows: usize,
    cols: usize,
    todo: &Bound<'_, PyAny>,
    free: &Bound<'_, PyAny>,
    reject_small: bool,
    min_cells: f64,
    min_side: i64,
) -> PyResult<Option<Boxes>> {
    let todo: Vec<bool> = copy::<u8>(py, todo)?.into_iter().map(|v| v != 0).collect();
    let free: Vec<bool> = copy::<u8>(py, free)?.into_iter().map(|v| v != 0).collect();
    Ok(py.detach(|| cover::greedy(rows, cols, todo, free, reject_small, min_cells, min_side)))
}

/// mesh_surface_z(positions, triangles, xs, ys, take_max) -> bytearray of float64 per
/// point, or None for input it does not take. positions: float64 (n * 3); triangles:
/// int64 (m * 3); xs, ys: float64 of one length.
#[pyfunction]
#[pyo3(signature = (positions, triangles, xs, ys, take_max))]
fn mesh_surface_z<'py>(
    py: Python<'py>,
    positions: &Bound<'py, PyAny>,
    triangles: &Bound<'py, PyAny>,
    xs: &Bound<'py, PyAny>,
    ys: &Bound<'py, PyAny>,
    take_max: bool,
) -> PyResult<Option<Bound<'py, PyByteArray>>> {
    let positions: Vec<f64> = copy(py, positions)?;
    let triangles: Vec<i64> = copy(py, triangles)?;
    let xs: Vec<f64> = copy(py, xs)?;
    let ys: Vec<f64> = copy(py, ys)?;
    let mut out = vec![0.0; xs.len()];
    let done = py.detach(|| {
        terrain::mesh_surface_z(
            &positions[..],
            &triangles,
            &xs[..],
            &ys[..],
            take_max,
            &mut out,
        )
    });
    Ok(done.then(|| doubles(py, &out)))
}

/// line_cells(points, radius, reach, x0, y0, spacing, rows, cols) -> bytearray of one
/// byte per cell (rows * cols), or None for input it does not take. points: float64
/// (n * 2); radius: float64 (n); reach: int64 (n).
#[pyfunction]
#[allow(clippy::too_many_arguments)]
#[pyo3(signature = (points, radius, reach, x0, y0, spacing, rows, cols))]
fn line_cells<'py>(
    py: Python<'py>,
    points: &Bound<'py, PyAny>,
    radius: &Bound<'py, PyAny>,
    reach: &Bound<'py, PyAny>,
    x0: f64,
    y0: f64,
    spacing: f64,
    rows: usize,
    cols: usize,
) -> PyResult<Option<Bound<'py, PyByteArray>>> {
    let points: Vec<f64> = copy(py, points)?;
    let radius: Vec<f64> = copy(py, radius)?;
    let reach: Vec<i64> = copy(py, reach)?;
    let mut out = vec![false; rows * cols];
    let done = py.detach(|| {
        terrain::line_cells(
            &points,
            &radius,
            &reach,
            (x0, y0),
            spacing,
            rows,
            cols,
            &mut out,
        )
    });
    if !done {
        return Ok(None);
    }
    let raw: Vec<u8> = out.into_iter().map(u8::from).collect();
    Ok(Some(PyByteArray::new(py, &raw)))
}

/// The segments of a `_propspace.SegmentIndex`, copied once: rows (ax, ay, bx, by, half)
/// as float64 (n * 5), the cells as (row, column) int64 pairs (k * 2) with their segment
/// lists (lengths, then the concatenated indices).
#[pyclass(frozen, module = "saearth_native")]
struct SegmentGridIndex {
    grid: terrain::SegmentGrid,
}

#[pymethods]
impl SegmentGridIndex {
    #[new]
    #[allow(clippy::too_many_arguments)]
    fn new(
        py: Python<'_>,
        segments: &Bound<'_, PyAny>,
        cell_keys: &Bound<'_, PyAny>,
        cell_counts: &Bound<'_, PyAny>,
        cell_members: &Bound<'_, PyAny>,
        cell_m: f64,
        reach: f64,
    ) -> PyResult<Self> {
        let flat: Vec<f64> = copy(py, segments)?;
        let keys: Vec<i64> = copy(py, cell_keys)?;
        let counts: Vec<i64> = copy(py, cell_counts)?;
        let members: Vec<i64> = copy(py, cell_members)?;
        if !flat.len().is_multiple_of(5) || keys.len() != 2 * counts.len() {
            return Err(PyValueError::new_err(
                "segments must be (n, 5); keys (k, 2)",
            ));
        }
        let segments: Vec<[f64; 5]> = flat.as_chunks::<5>().0.to_vec();
        if segments.iter().flatten().any(|v| !v.is_finite()) {
            return Err(PyValueError::new_err("segments must be finite"));
        }
        let mut cells = std::collections::HashMap::new();
        let mut at = 0usize;
        for (k, &n) in counts.iter().enumerate() {
            let n = usize::try_from(n).map_err(|_| PyValueError::new_err("bad count"))?;
            let end = at + n;
            let part = members
                .get(at..end)
                .ok_or_else(|| PyValueError::new_err("members too short"))?;
            let list: Vec<usize> = part
                .iter()
                .map(|&i| usize::try_from(i).ok().filter(|i| *i < segments.len()))
                .collect::<Option<_>>()
                .ok_or_else(|| PyValueError::new_err("segment index out of range"))?;
            cells.insert((keys[2 * k], keys[2 * k + 1]), list);
            at = end;
        }
        Ok(SegmentGridIndex {
            grid: terrain::SegmentGrid {
                segments,
                cells,
                cell_m,
                reach,
            },
        })
    }

    /// hits(x, y, margin) -> bytearray of one byte per point, or None for input it does
    /// not take.
    fn hits<'py>(
        &self,
        py: Python<'py>,
        x: &Bound<'py, PyAny>,
        y: &Bound<'py, PyAny>,
        margin: f64,
    ) -> PyResult<Option<Bound<'py, PyByteArray>>> {
        let xs: Vec<f64> = copy(py, x)?;
        let ys: Vec<f64> = copy(py, y)?;
        Ok(self.grid.hits(&xs, &ys, margin).map(|v| {
            let raw: Vec<u8> = v.into_iter().map(u8::from).collect();
            PyByteArray::new(py, &raw)
        }))
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("TERRAIN_API_VERSION", TERRAIN_API_VERSION)?;
    m.add_class::<SurfaceIndex>()?;
    m.add_class::<SegmentGridIndex>()?;
    m.add_function(wrap_pyfunction!(cell_min_rows, m)?)?;
    m.add_function(wrap_pyfunction!(greedy_cover, m)?)?;
    m.add_function(wrap_pyfunction!(mesh_surface_z, m)?)?;
    m.add_function(wrap_pyfunction!(line_cells, m)?)?;
    Ok(())
}
