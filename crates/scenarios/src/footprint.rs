//! Storage footprint report: which ledger entries each entry point writes, rendered as markdown.
//!
//! Reviewers use it to see storage footprint changes in a PR (`scripts/storage_footprint.sh`).
//!
//! The test host does not expose the transaction footprint, so the report combines two sources:
//! * written keys are exact: the host's ledger entries are diffed around each call (an entry is
//!   created, updated or deleted), and
//! * read/write counts come from the host's invocation metering, which counts every entry in the
//!   footprint (including entries only read and TTL bumps). Which keys were read is not reported.
//!
//! Entry points are measured through [`Recorder::run`], which must wrap exactly one contract call.
use crate::{h, Ctx, DAY, USDC};
use soroban_sdk::testutils::Address as _;
use soroban_sdk::xdr::{ContractDataDurability, LedgerEntryData, LedgerKey, ScAddress, ScVal};
use soroban_sdk::{Address, Env};
use sp_common::types::{DisputeReason, Outcome, Role};
use std::cell::RefCell;
use std::fmt::Write as _;

type Entries = Vec<(LedgerKey, Option<LedgerEntryData>)>;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Change {
    Created,
    Updated,
    Deleted,
}

impl Change {
    fn as_str(self) -> &'static str {
        match self {
            Change::Created => "created",
            Change::Updated => "updated",
            Change::Deleted => "deleted",
        }
    }
}

struct Written {
    change: Change,
    contract: String,
    durability: &'static str,
    key: String,
}

struct Row {
    label: String,
    reads: u32,
    writes: u32,
    written: Vec<Written>,
}

fn snapshot(env: &Env) -> Entries {
    env.host()
        .get_stored_entries()
        .unwrap()
        .into_iter()
        .map(|(k, v)| ((*k).clone(), v.map(|(e, _)| e.data.clone())))
        .collect()
}

fn sc_address(a: &Address) -> ScAddress {
    a.into()
}

/// Records and renders the footprint of each entry point run through it.
pub struct Recorder<'a> {
    c: &'a Ctx,
    /// Contracts and well-known accounts, so keys read `group_buy` / `organizer` not `C…`.
    labels: Vec<(ScAddress, &'static str)>,
    /// Other addresses, numbered in order of first appearance (stable for a deterministic run).
    others: RefCell<Vec<ScAddress>>,
    rows: RefCell<Vec<Row>>,
}

impl<'a> Recorder<'a> {
    pub fn new(c: &'a Ctx) -> Self {
        let labels = vec![
            (sc_address(&c.cfg.address), "config"),
            (sc_address(&c.reg.address), "registry"),
            (sc_address(&c.rep.address), "reputation"),
            (sc_address(&c.bond.address), "supplier_bond"),
            (sc_address(&c.gb.address), "group_buy"),
            (sc_address(&c.dis.address), "disputes"),
            (sc_address(&c.token.address), "usdc"),
            (sc_address(&c.admin), "admin"),
            (sc_address(&c.treasury), "treasury"),
            (sc_address(&c.attestor), "attestor"),
            (sc_address(&c.arbiter), "arbiter"),
            (sc_address(&c.supplier), "supplier"),
            (sc_address(&c.organizer), "organizer"),
        ];
        Recorder {
            c,
            labels,
            others: RefCell::new(Vec::new()),
            rows: RefCell::new(Vec::new()),
        }
    }

    /// Runs `f`, which must make exactly one contract call, and records its footprint as `label`.
    pub fn run<R>(&self, label: &str, f: impl FnOnce() -> R) -> R {
        let before = snapshot(&self.c.env);
        let out = f();
        let after = snapshot(&self.c.env);
        let res = self.c.env.cost_estimate().resources();
        let mut written = self.diff(&before, &after);
        written.sort_by(|a, b| {
            (&a.contract, a.durability, &a.key).cmp(&(&b.contract, b.durability, &b.key))
        });
        self.rows.borrow_mut().push(Row {
            label: label.to_string(),
            reads: res.disk_read_entries + res.memory_read_entries,
            writes: res.write_entries,
            written,
        });
        out
    }

    fn diff(&self, before: &Entries, after: &Entries) -> Vec<Written> {
        let mut out = Vec::new();
        for (key, after_v) in after {
            let before_v = before
                .iter()
                .find(|(k, _)| k == key)
                .and_then(|(_, v)| v.as_ref());
            let change = match (before_v, after_v) {
                (None, Some(_)) => Change::Created,
                (Some(b), Some(a)) if b != a => Change::Updated,
                (Some(_), None) => Change::Deleted,
                _ => continue,
            };
            let (contract, durability, key) = self.describe(key);
            out.push(Written {
                change,
                contract,
                durability,
                key,
            });
        }
        out
    }

    fn describe(&self, key: &LedgerKey) -> (String, &'static str, String) {
        match key {
            LedgerKey::ContractData(cd) => {
                let durability = match cd.durability {
                    ContractDataDurability::Persistent => "persistent",
                    ContractDataDurability::Temporary => "temporary",
                };
                let k = match &cd.key {
                    ScVal::LedgerKeyContractInstance => "<instance>".to_string(),
                    // The nonce value is random per run; only the fact that one is written matters.
                    ScVal::LedgerKeyNonce(_) => "<auth nonce>".to_string(),
                    other => self.val(other),
                };
                (self.address(&cd.contract), durability, k)
            }
            other => ("-".to_string(), "-", format!("{other:?}")),
        }
    }

    fn address(&self, a: &ScAddress) -> String {
        if let Some((_, name)) = self.labels.iter().find(|(l, _)| l == a) {
            return name.to_string();
        }
        let mut others = self.others.borrow_mut();
        let i = others.iter().position(|o| o == a).unwrap_or_else(|| {
            others.push(a.clone());
            others.len() - 1
        });
        format!("addr#{}", i + 1)
    }

    /// Compact rendering of a storage key: `Pool(1)`, `Commit(1, addr#2)`.
    fn val(&self, v: &ScVal) -> String {
        match v {
            ScVal::Bool(b) => b.to_string(),
            ScVal::Void => "()".to_string(),
            ScVal::U32(n) => n.to_string(),
            ScVal::I32(n) => n.to_string(),
            ScVal::U64(n) => n.to_string(),
            ScVal::I64(n) => n.to_string(),
            ScVal::U128(p) => (((p.hi as u128) << 64) | p.lo as u128).to_string(),
            ScVal::I128(p) => (((p.hi as i128) << 64) | p.lo as i128).to_string(),
            ScVal::Symbol(s) => s.to_utf8_string_lossy(),
            ScVal::String(s) => format!("{:?}", s.to_utf8_string_lossy()),
            ScVal::Bytes(b) => {
                let hex: String = b.iter().take(4).map(|x| format!("{x:02x}")).collect();
                format!("0x{hex}…")
            }
            ScVal::Address(a) => self.address(a),
            ScVal::Vec(Some(items)) => {
                let mut parts = items.iter();
                match items.first() {
                    Some(ScVal::Symbol(name)) => {
                        parts.next();
                        let args: Vec<String> = parts.map(|p| self.val(p)).collect();
                        if args.is_empty() {
                            name.to_utf8_string_lossy()
                        } else {
                            format!("{}({})", name.to_utf8_string_lossy(), args.join(", "))
                        }
                    }
                    _ => {
                        let all: Vec<String> = parts.map(|p| self.val(p)).collect();
                        format!("[{}]", all.join(", "))
                    }
                }
            }
            ScVal::Map(Some(m)) => {
                let all: Vec<String> = m
                    .iter()
                    .map(|e| format!("{}: {}", self.val(&e.key), self.val(&e.val)))
                    .collect();
                format!("{{{}}}", all.join(", "))
            }
            other => {
                let s = format!("{other:?}");
                s.chars().take(60).collect()
            }
        }
    }

    /// The report for one entry point, or `None` if it was not recorded.
    pub fn render_entry(&self, label: &str) -> Option<String> {
        let rows = self.rows.borrow();
        let row = rows.iter().find(|r| r.label == label)?;
        let mut out = String::new();
        writeln!(out, "### `{}`\n", row.label).unwrap();
        writeln!(
            out,
            "Metered footprint: {} entries read, {} written. Keys changed: {}.\n",
            row.reads,
            row.writes,
            row.written.len()
        )
        .unwrap();
        if row.written.is_empty() {
            writeln!(out, "No ledger entries changed.").unwrap();
        } else {
            writeln!(out, "| Change | Contract | Durability | Key |").unwrap();
            writeln!(out, "|---|---|---|---|").unwrap();
            for w in &row.written {
                writeln!(
                    out,
                    "| {} | `{}` | {} | `{}` |",
                    w.change.as_str(),
                    w.contract,
                    w.durability,
                    w.key
                )
                .unwrap();
            }
        }
        Some(out)
    }

    /// The full markdown report: a summary table followed by one section per entry point.
    pub fn render(&self) -> String {
        let mut out = String::new();
        writeln!(out, "## Storage footprint by entry point\n").unwrap();
        writeln!(
            out,
            "Generated by `scripts/storage_footprint.sh` from the scenario suite. Reads and writes \
             are metered entry counts (TTL bumps and read-only entries included); the key lists show \
             entries whose data changed.\n"
        )
        .unwrap();
        writeln!(out, "| Entry point | Reads | Writes | Keys changed |").unwrap();
        writeln!(out, "|---|---:|---:|---:|").unwrap();
        let labels: Vec<String> = self.rows.borrow().iter().map(|r| r.label.clone()).collect();
        for r in self.rows.borrow().iter() {
            writeln!(
                out,
                "| `{}` | {} | {} | {} |",
                r.label,
                r.reads,
                r.writes,
                r.written.len()
            )
            .unwrap();
        }
        out.push('\n');
        for label in labels {
            out.push_str(&self.render_entry(&label).unwrap());
            out.push('\n');
        }
        out
    }
}

/// Runs the standard lifecycle (register, pool, commit, deliver, dispute, settle, refund) and
/// records each entry point once, at the first call that exercises it.
pub fn standard_scenario(c: &Ctx) -> Recorder<'_> {
    let rec = Recorder::new(c);
    let e = &c.env;

    // A fresh trader goes through onboarding with the footprint recorded.
    let t0 = Address::generate(e);
    rec.run("registry.register", || {
        c.reg.register(&t0, &Role::Trader, &h(e, 1), &None)
    });
    rec.run("registry.attest", || {
        c.reg.attest(&c.attestor, &t0, &Role::Trader, &h(e, 2), &1)
    });
    c.mint.mint(&t0, &(1_000 * USDC));

    let pool = rec.run("group_buy.create_pool", || c.pool(100));
    rec.run("group_buy.commit", || c.gb.commit(&t0, &pool, &60));
    let others = [c.trader(), c.trader(), c.trader()];
    c.gb.commit(&others[0], &pool, &60);
    c.gb.commit(&others[1], &pool, &100);
    c.gb.commit(&others[2], &pool, &200);
    c.advance(3 * DAY);
    rec.run("group_buy.close", || c.gb.close(&pool));
    rec.run("group_buy.accept", || c.gb.accept(&c.supplier, &pool, &0));
    rec.run("group_buy.dispatch", || {
        c.gb.dispatch(&c.supplier, &pool, &None)
    });
    rec.run("group_buy.confirm_delivery", || {
        c.gb.confirm_delivery(&c.organizer, &pool, &420, &h(e, 5))
    });
    let id = rec.run("disputes.open", || {
        c.dis
            .open(&others[2], &pool, &DisputeReason::Damaged, &1, &h(e, 3))
    });
    rec.run("disputes.resolve", || {
        c.dis
            .resolve(&c.arbiter, &id, &Outcome::ReleaseToSupplier, &h(e, 4))
    });
    rec.run("group_buy.confirm_pickup", || {
        c.gb.confirm_pickup(&t0, &pool)
    });
    c.advance(48 * 3600);
    rec.run("group_buy.settle", || c.gb.settle(&pool));
    rec.run("group_buy.claim_refund", || c.gb.claim_refund(&t0, &pool));
    rec.run("group_buy.push_refunds", || c.gb.push_refunds(&pool, &10));
    rec
}
