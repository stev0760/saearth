//! The Python module `saearth_native`. Thin wrappers only: argument conversion, the GIL
//! released around the work, errors as `ValueError`. The encoder is in `dxt.rs`.

use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::pybacked::PyBackedBytes;
use pyo3::types::PyBytes;

use crate::dxt::{self, Format, Job};

/// Bumped whenever the output of any function here changes; the Python side uses the
/// native module only when this matches what it expects.
const API_VERSION: u32 = 1;

fn value_error(e: dxt::Error) -> PyErr {
    PyValueError::new_err(e.0)
}

fn format_of(compression: &str, has_alpha: bool) -> PyResult<Format> {
    match (compression, has_alpha) {
        ("dxt1", false) => Ok(Format::Dxt1),
        ("dxt1", true) => Ok(Format::Dxt1Alpha),
        ("dxt5", _) => Ok(Format::Dxt5),
        _ => Err(PyValueError::new_err(format!(
            "compression {compression:?} must be 'dxt1' or 'dxt5'"
        ))),
    }
}

fn to_bytes<'py>(py: Python<'py>, levels: &[Vec<u8>]) -> Vec<Bound<'py, PyBytes>> {
    levels.iter().map(|l| PyBytes::new(py, l)).collect()
}

/// Run `f` without the GIL, on a pool of `threads` threads when given, otherwise on the
/// global rayon pool (one thread per core).
fn run<T: Send>(
    py: Python<'_>,
    threads: Option<usize>,
    f: impl FnOnce() -> Result<T, dxt::Error> + Send,
) -> PyResult<T> {
    let done = py.detach(|| match threads {
        None => Ok(f()),
        Some(n) => rayon::ThreadPoolBuilder::new()
            .num_threads(n.max(1))
            .build()
            .map(|pool| pool.install(f))
            .map_err(|e| e.to_string()),
    });
    match done {
        Ok(Ok(value)) => Ok(value),
        Ok(Err(e)) => Err(value_error(e)),
        Err(pool) => Err(PyRuntimeError::new_err(pool)),
    }
}

/// downsample(pixels, width, height) -> bytes: the next mip level (box filter).
#[pyfunction]
fn downsample<'py>(
    py: Python<'py>,
    pixels: &[u8],
    width: usize,
    height: usize,
) -> PyResult<Bound<'py, PyBytes>> {
    let out = run(py, None, || dxt::downsample(pixels, width, height))?;
    Ok(PyBytes::new(py, &out))
}

/// mip_chain(pixels, width, height) -> list[bytes]: level 0 and every smaller level.
#[pyfunction]
fn mip_chain<'py>(
    py: Python<'py>,
    pixels: &[u8],
    width: usize,
    height: usize,
) -> PyResult<Vec<Bound<'py, PyBytes>>> {
    let out = run(py, None, || dxt::mip_chain(pixels, width, height))?;
    Ok(to_bytes(py, &out))
}

/// encode_dxt1(pixels, width, height, alpha) -> bytes: one DXT1 level.
#[pyfunction]
fn encode_dxt1<'py>(
    py: Python<'py>,
    pixels: &[u8],
    width: usize,
    height: usize,
    alpha: bool,
) -> PyResult<Bound<'py, PyBytes>> {
    let out = run(py, None, || dxt::encode_dxt1(pixels, width, height, alpha))?;
    Ok(PyBytes::new(py, &out))
}

/// encode_dxt5(pixels, width, height) -> bytes: one DXT5 level.
#[pyfunction]
fn encode_dxt5<'py>(
    py: Python<'py>,
    pixels: &[u8],
    width: usize,
    height: usize,
) -> PyResult<Bound<'py, PyBytes>> {
    let out = run(py, None, || dxt::encode_dxt5(pixels, width, height))?;
    Ok(PyBytes::new(py, &out))
}

/// encode_textures(jobs, threads=None) -> list[list[bytes]]
///
/// Each job is (pixels, width, height, compression, has_alpha, mipmaps), compression
/// 'dxt1' or 'dxt5'. Returns the stored levels of each texture, in input order. The
/// textures are encoded in parallel without the GIL; `threads` picks the pool size
/// (default: one thread per core). The bytes do not depend on it.
#[pyfunction]
#[pyo3(signature = (jobs, threads=None))]
fn encode_textures<'py>(
    py: Python<'py>,
    jobs: Vec<(PyBackedBytes, usize, usize, String, bool, bool)>,
    threads: Option<usize>,
) -> PyResult<Vec<Vec<Bound<'py, PyBytes>>>> {
    let mut specs = Vec::with_capacity(jobs.len());
    for (pixels, width, height, compression, has_alpha, mipmaps) in &jobs {
        specs.push((
            pixels,
            *width,
            *height,
            format_of(compression, *has_alpha)?,
            *mipmaps,
        ));
    }
    let out = run(py, threads, || {
        let jobs: Vec<Job<'_>> = specs
            .iter()
            .map(|&(pixels, width, height, format, mipmaps)| Job {
                pixels: pixels.as_ref(),
                width,
                height,
                format,
                mipmaps,
            })
            .collect();
        dxt::encode_textures(&jobs)
    })?;
    Ok(out.iter().map(|levels| to_bytes(py, levels)).collect())
}

/// _pow_half(x) -> float: the `x ** 0.5` the encoder computes, for the gate's check that
/// it is the C library's pow (which differs from sqrt for some inputs) and not sqrt.
#[pyfunction]
fn _pow_half(x: f64) -> f64 {
    dxt::pow_half(x)
}

type Pair = ((f64, f64, f64), (f64, f64, f64));

fn pair((a, b): (dxt::Vec3, dxt::Vec3)) -> Pair {
    ((a[0], a[1], a[2]), (b[0], b[1], b[2]))
}

fn points(pts: Vec<(i32, i32, i32)>) -> PyResult<Vec<dxt::Rgb>> {
    if pts.is_empty() || pts.len() > 16 {
        return Err(PyValueError::new_err("a block has 1..16 points"));
    }
    Ok(pts.into_iter().map(|(r, g, b)| [r, g, b]).collect())
}

/// _principal_endpoints(pts) -> ((r, g, b), (r, g, b)): the float endpoints before
/// quantising, for the gate's bit-for-bit check against the Python function.
#[pyfunction]
fn _principal_endpoints(pts: Vec<(i32, i32, i32)>) -> PyResult<Pair> {
    Ok(pair(dxt::principal_endpoints(&points(pts)?)))
}

/// _refit(pts, idx, four) -> endpoints or None: the least-squares refit, for the gate.
#[pyfunction]
fn _refit(pts: Vec<(i32, i32, i32)>, idx: Vec<u8>, four: bool) -> PyResult<Option<Pair>> {
    let fit = dxt::refit_for_check(&points(pts)?, &idx, four).map_err(value_error)?;
    Ok(fit.map(pair))
}

/// _quantise(r, g, b) -> int: the 565 value of float endpoints, for the gate.
#[pyfunction]
fn _quantise(r: f64, g: f64, b: f64) -> u16 {
    dxt::quantise([r, g, b])
}

#[pymodule]
fn saearth_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(_pow_half, m)?)?;
    m.add_function(wrap_pyfunction!(_principal_endpoints, m)?)?;
    m.add_function(wrap_pyfunction!(_refit, m)?)?;
    m.add_function(wrap_pyfunction!(_quantise, m)?)?;
    m.add("API_VERSION", API_VERSION)?;
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    m.add_function(wrap_pyfunction!(downsample, m)?)?;
    m.add_function(wrap_pyfunction!(mip_chain, m)?)?;
    m.add_function(wrap_pyfunction!(encode_dxt1, m)?)?;
    m.add_function(wrap_pyfunction!(encode_dxt5, m)?)?;
    m.add_function(wrap_pyfunction!(encode_textures, m)?)?;
    crate::python_water::register(m)?;
    crate::python_terrain::register(m)?;
    Ok(())
}
