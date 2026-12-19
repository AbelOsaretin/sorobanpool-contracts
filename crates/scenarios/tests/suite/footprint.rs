//! Snapshot of the storage footprint report for one entry point (`group_buy.commit`).
//! A change to what `commit` reads or writes fails here; review the diff, then regenerate with
//! `UPDATE_SNAPSHOTS=1 cargo test -p scenarios footprint`.
use scenarios::{footprint, setup};
use std::path::PathBuf;

fn snapshot_path(name: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("tests/snapshots")
        .join(name)
}

#[test]
fn commit_footprint_matches_snapshot() {
    let c = setup();
    let section = footprint::standard_scenario(&c)
        .render_entry("group_buy.commit")
        .expect("group_buy.commit is part of the standard scenario");

    let path = snapshot_path("group_buy_commit.md");
    if std::env::var("UPDATE_SNAPSHOTS").is_ok() {
        std::fs::write(&path, &section).unwrap();
    }
    let expected = std::fs::read_to_string(&path)
        .unwrap_or_else(|e| panic!("{}: {e} (run with UPDATE_SNAPSHOTS=1)", path.display()));
    assert_eq!(
        section, expected,
        "storage footprint of group_buy.commit changed; regenerate with UPDATE_SNAPSHOTS=1 if intended"
    );
}

#[test]
fn report_is_deterministic_and_covers_every_entry_point() {
    let render = || footprint::standard_scenario(&setup()).render();
    let report = render();
    assert_eq!(report, render());
    for entry in [
        "registry.register",
        "group_buy.create_pool",
        "group_buy.settle",
        "disputes.open",
    ] {
        assert!(
            report.contains(&format!("### `{entry}`")),
            "missing {entry}"
        );
    }
    // Written keys are named, not raw XDR or random nonces.
    assert!(report.contains("`Pool(1)`"));
    assert!(!report.contains("ScNonceKey"));
}
