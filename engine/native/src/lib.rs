//! Native helpers for the saearth engine. The Python code in `saearth` stays the
//! reference; everything here must give the same bytes (the gate is
//! `engine/tests/test_native_dxt.py`).

#![forbid(unsafe_code)]

pub mod cover;
pub mod dxt;
pub mod terrain;
pub mod water;

#[cfg(feature = "python")]
mod python;
#[cfg(feature = "python")]
mod python_terrain;
#[cfg(feature = "python")]
mod python_water;
