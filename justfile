# Common developer recipes for SorobanPool contracts

default:
    @just --list

# Check code formatting and run clippy linter
lint:
    cargo fmt --all -- --check
    cargo clippy --workspace --all-targets -- -D warnings

# Build contracts reproducibly to WASM and print hashes
build:
    cargo build --workspace
    scripts/build.sh

# Run all workspace unit and scenario tests
test:
    cargo test --workspace

# Run client walkthrough example
example:
    cargo run -p examples

# Validate deployments JSON schema
schema:
    python3 scripts/validate_deployments.py

# Compare recorded wasm hashes with the chain (add `--wasm-dir` to also check a local build)
verify-deployment network *args:
    python3 scripts/compare_wasm_hashes.py {{network}} {{args}}

# Markdown report of the ledger entries each entry point writes
footprint:
    scripts/storage_footprint.sh

# Run the Python script unit tests
script-tests:
    python3 -m unittest discover -s scripts -p 'test_*.py'

# Check markdown links across documentation
links:
    python3 scripts/check_markdown_links.py

# Generate and verify TypeScript bindings for all contracts
bindings:
    scripts/bindings.sh

# Export contract errors.json and events.json artifacts
artifacts:
    python3 scripts/export_artifacts.py

# Fail if docs/errors.md or docs/events.md drift from the artifacts
docs-check:
    python3 scripts/export_artifacts.py --check

# Generate line coverage summary report
cov:
    cargo llvm-cov --workspace --summary-only

# Same checks as CI in one command: fmt, clippy, typos, link check, test. Stops at the first failure
check:
    scripts/check.sh

# Run full validation suite (lint, build, test, schema, links, bindings, artifacts)
check-full: lint test schema links bindings artifacts
