//! Prints the storage footprint report (markdown) for the standard scenario.
//! Usage: `cargo run -p scenarios --bin storage_footprint [-- <output file>]`
use scenarios::{footprint, setup};

fn main() {
    let c = setup();
    let report = footprint::standard_scenario(&c).render();
    match std::env::args().nth(1) {
        Some(path) => std::fs::write(&path, report).unwrap_or_else(|e| panic!("write {path}: {e}")),
        None => print!("{report}"),
    }
}
