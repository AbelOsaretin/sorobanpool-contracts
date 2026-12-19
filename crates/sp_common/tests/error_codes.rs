//! Every contract `Error` code must be unique across the workspace so the off-chain error map
//! (`artifacts/errors.json`, `bindings/errors.ts`) is unambiguous. `scripts/error_ranges.py`
//! enforces the exact per-contract ranges; this test fails the Rust build on duplicates.
use std::collections::BTreeMap;
use std::fs;
use std::path::PathBuf;

/// `(contract, name, code)` for every variant of every `pub enum Error` under `contracts/`.
fn error_codes() -> Vec<(String, String, u32)> {
    let contracts = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../contracts");
    let mut dirs: Vec<_> = fs::read_dir(&contracts)
        .expect("contracts dir")
        .map(|e| e.unwrap().path())
        .collect();
    dirs.sort();
    let mut out = Vec::new();
    for dir in dirs {
        let Ok(src) = fs::read_to_string(dir.join("src/lib.rs")) else {
            continue;
        };
        let contract = dir.file_name().unwrap().to_string_lossy().into_owned();
        let Some(start) = src.find("pub enum Error {") else {
            continue;
        };
        let body = &src[start..];
        let body = &body[..body.find("\n}").expect("unterminated Error enum")];
        for line in body.lines().skip(1) {
            let line = line.trim();
            if let Some((name, code)) = line.trim_end_matches(',').split_once('=') {
                if let Ok(code) = code.trim().parse() {
                    out.push((contract.clone(), name.trim().to_string(), code));
                }
            }
        }
    }
    out
}

#[test]
fn error_codes_are_unique_across_all_contracts() {
    let codes = error_codes();
    assert!(
        codes.len() > 50,
        "parsed too few error codes: {}",
        codes.len()
    );
    let mut seen: BTreeMap<u32, String> = BTreeMap::new();
    for (contract, name, code) in &codes {
        let here = format!("{contract}::{name}");
        if let Some(prev) = seen.insert(*code, here.clone()) {
            panic!("duplicate error code {code}: {prev} and {here}");
        }
    }
}

#[test]
fn error_names_are_unique_within_a_contract() {
    let mut seen = std::collections::BTreeSet::new();
    for (contract, name, _) in error_codes() {
        assert!(
            seen.insert((contract.clone(), name.clone())),
            "duplicate error name {contract}::{name}"
        );
    }
}

#[test]
fn each_contract_stays_inside_one_hundred_block() {
    let mut block: BTreeMap<String, u32> = BTreeMap::new();
    for (contract, name, code) in error_codes() {
        let b = code / 100;
        let first = *block.entry(contract.clone()).or_insert(b);
        assert_eq!(
            first, b,
            "{contract}::{name} ({code}) leaves the {contract} range"
        );
    }
    let mut owners: BTreeMap<u32, String> = BTreeMap::new();
    for (contract, b) in block {
        if let Some(other) = owners.insert(b, contract.clone()) {
            panic!("{other} and {contract} share the {b}xx error range");
        }
    }
}
