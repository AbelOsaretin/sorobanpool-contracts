# Contributing
- Branches: `feat/…`, `fix/…`, `chore/…`. Conventional Commits. Squash merges.
- Every PR must build, pass fmt/clippy/tests, update docs, and reference an issue.
- No `unwrap()`/`expect()` in contract code. Never commit secrets.
- Escrow, settlement, disputes and bond changes need two maintainer reviews.

## Pre-commit and CI checks

Run the local check script before pushing to mirror CI checks (fmt, clippy `-D warnings`, and tests using the pinned toolchain from `rust-toolchain.toml`):

```bash
./scripts/check.sh
```

To automatically run these checks on every `git commit`, install the pre-commit hook:

```bash
./scripts/check.sh --install-hook
```

### CI caching

The `rust`, `bindings` and `coverage` jobs use `Swatinem/rust-cache`, which caches
`~/.cargo/registry`, `~/.cargo/git` and `target/`. The cache key is built from the
`Cargo.lock` hash, the toolchain version and the job's `shared-key`, so a dependency
bump produces a fresh entry and anything else restores the previous one.

- Only pushes to `main` save a cache; pull requests restore it read-only. This keeps
  PR branches from filling the quota with one-off entries.
- GitHub gives a repository 10 GB of Actions cache in total. Entries not used for
  7 days are removed, and the oldest entries are evicted once the limit is hit. Each
  job keeps one entry per `Cargo.lock`, and `rust-cache` drops the workspace's own
  crates before saving so entries stay small.
- Check current usage under *Actions → Caches*, or with `gh cache list`.
- A stale or corrupt cache can be deleted with `gh cache delete <key>`.

### Unused dependencies

The `unused-deps` job runs [`cargo machete`](https://github.com/bnjbvr/cargo-machete) and
fails on any dependency a crate declares but never uses (unused crates grow the wasm
and the audit surface). Run `cargo machete` locally to check. If it flags a dependency
that is really needed (for example one used only by a macro), allow-list it in that
crate's `Cargo.toml` and say why:

```toml
[package.metadata.cargo-machete]
# used by the `contractimpl` macro expansion, not named in source
ignored = ["some-crate"]
```

## Common Tasks (`justfile`)

A `justfile` is provided for common developer workflows. Run `just --list` to view available targets:

| Command | Action | Wrapped Command |
|---|---|---|
| `just lint` | Code style & clippy checks | `cargo fmt --all -- --check` && `cargo clippy --workspace --all-targets -- -D warnings` |
| `just build` | Build contracts & workspace | `cargo build --workspace` && `stellar contract build` |
| `just test` | Run all workspace tests | `cargo test --workspace` |
| `just bindings` | Regenerate TypeScript bindings | `scripts/bindings.sh` |
| `just artifacts` | Export errors & events JSON | `python3 scripts/export_artifacts.py` |
| `just cov` | Run test line coverage | `cargo llvm-cov --workspace --summary-only` |
| `cargo machete` | Fail on unused dependencies | (CI job `unused-deps`) |
| `just check` | Full local CI check suite | `just lint test bindings artifacts` |

## Adding a new contract function

See **[docs/adding-a-function.md](docs/adding-a-function.md)** for the full step-by-step checklist: implementation → tests → WASM build → TypeScript bindings → artifact export → docs → downstream notifications.

## Release Process

Release artifacts and checksums are automatically compiled and published by `.github/workflows/release.yml`:

1. Ensure all CI checks pass on `main` and the workspace version in `Cargo.toml` is up to date.
2. Push a version tag matching `v*` (e.g. `v0.1.0`):
   ```bash
   git tag v0.1.0
   git push origin v0.1.0
   ```
3. The release workflow builds all contract WASMs via `scripts/build.sh`, exports `errors.json` and `events.json`, generates a comprehensive `SHA256SUMS` manifest, and creates a tagged GitHub Release with automated changelog notes.
