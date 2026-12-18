#![no_std]
//! Shared types, math, cross-contract clients and TTL helpers for `SorobanPool`.
//!
//! This is the only crate that enables `clippy::pedantic` (CI runs clippy with `-D warnings`, so a
//! pedantic finding fails the build). The exceptions below are deliberate:
//!
//! - `needless_pass_by_value`: Soroban host types (`Env`, `Address`, `Vec`, ...) are cheap handles
//!   that the SDK and the `#[contractclient]` macro expect by value; borrowing them would change the
//!   public client API for no gain.
//! - `must_use_candidate`: the arithmetic helpers are pure and every caller uses the result, so
//!   `#[must_use]` on each would add noise without catching real mistakes.
#![warn(clippy::pedantic)]
#![allow(clippy::needless_pass_by_value, clippy::must_use_candidate)]

pub mod clients;
pub mod events;
pub mod math;
pub mod ttl;
pub mod types;

/// Basis points denominator.
pub const BPS_DENOMINATOR: u32 = 10_000;

/// Well-known keys for `config.get_address`.
pub mod keys {
    use soroban_sdk::{symbol_short, Symbol};
    pub const REGISTRY: Symbol = symbol_short!("registry");
    pub const GROUP_BUY: Symbol = symbol_short!("group_buy");
    pub const DISPUTES: Symbol = symbol_short!("disputes");
    pub const BOND: Symbol = symbol_short!("bond");
    pub const REPUTATION: Symbol = symbol_short!("rep");
}
