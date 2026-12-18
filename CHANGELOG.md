# Changelog

All notable changes to the SorobanPool contracts are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Release notes are taken from this file: pushing a `v*` tag publishes the section whose heading
matches the tag (`v0.1.0` → `## [0.1.0]`). See [CONTRIBUTING.md](CONTRIBUTING.md#release-process).

## [Unreleased]

### Added

- Disputes: paged per-pool open-dispute view and a per-pool open-dispute cap.
- Group buy: `dispute_deadline` view, member limits, withdrawal locks and admin cancellation.
- Error codes for zero page size and closed evidence.
- Centralised rounding helpers and an error-range validator (`scripts/error_ranges.py`).
- Deployment tooling: `deployments/schema.json`, `scripts/validate_deployments.py`, reproducible
  WASM builds and a markdown link checker.
- Scheduled fuzzing workflow and admin-transfer handover with TTL and event tests.
- `CHANGELOG.md` and release-notes extraction (`scripts/release_notes.py`) for tagged releases.
- `scripts/storage_footprint.sh`: markdown report of the ledger entries each entry point writes,
  attached to every CI run, with a snapshot test for `group_buy.commit`.
- `scripts/compare_wasm_hashes.py`: compares `deployments/<network>.json` wasm hashes with the
  on-chain code (and optionally a local build) and reports mismatches.
- Deployment validation rejects duplicate contract addresses and a `network` that does not match
  the file name.

### Changed

- Release workflow publishes the matching `CHANGELOG.md` section instead of auto-generated notes.
- Organizer fee caps, fee rounding, reject reason and member count semantics tightened.

### Fixed

- A supplier can no longer commit to, or organize, their own pool.
- Pools that fill early no longer wait out the accept window in tests.

## [0.1.0] - Unreleased

Initial release of the SorobanPool contract suite: `config`, `registry`, `reputation`,
`supplier_bond`, `group_buy`, `disputes` and the `smart_wallet` account contract.
