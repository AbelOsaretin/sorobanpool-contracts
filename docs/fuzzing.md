# Fuzzing and reproducing a failure

The fuzz and property tests in `crates/scenarios/tests/suite/fuzz.rs` run randomised operation sequences against the
whole contract suite. CI runs a small budget on every PR; `.github/workflows/fuzz.yml` runs a larger one weekly and on
demand (`workflow_dispatch`, input `fuzz_cases`, default 500).

## Environment variables

| Variable | Effect |
|---|---|
| `FUZZ_CASES` (or `PROPTEST_CASES`) | Cases per property. Defaults to the value in the test (30 to 40). |
| `PROPTEST_RNG_SEED` | Fixes the seed (a `u64`). Unset means a fresh random seed each run. |

## Reading a failure

Every fuzz test prints its seed and replay command to stderr. The test harness shows that output only when a test
fails, so a red run contains:

```
---- fuzz::random_sequences_conserve_tokens_and_fail_cleanly stdout ----
fuzz seed: 1482936529913744851
replay with: PROPTEST_RNG_SEED=1482936529913744851 FUZZ_CASES=500 cargo test -p scenarios --test main random_sequences_conserve_tokens_and_fail_cleanly
```

Proptest also prints the shrunk `minimal failing input` below it.

## Replaying

Copy the `replay with:` line and run it from the repo root. The same seed and case count regenerate the same inputs, so
the failure reproduces. Keep `FUZZ_CASES` identical to the failing run: a different count changes which cases run.

In CI, open the failed `fuzz` job log and copy the line from the failing test's output.

After fixing the bug, add the shrunk input as a plain `#[test]` regression (see
`early_filled_pool_past_accept_window_is_refunded` in `fuzz.rs`).
