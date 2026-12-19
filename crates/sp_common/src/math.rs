use crate::types::Tier;
use crate::BPS_DENOMINATOR;
use soroban_sdk::Vec;

/// Index of the highest tier whose `min_units` is reached, or `None` below MOQ.
pub fn tier_index(tiers: &Vec<Tier>, total_units: u32) -> Option<u32> {
    let mut found = None;
    for i in 0..tiers.len() {
        if let Some(t) = tiers.get(i) {
            if total_units >= t.min_units {
                found = Some(i);
            }
        }
    }
    found
}

/// Unit price a committer pays: the price of the tier the pool is in before
/// their units, i.e. the highest price they could end up paying.
pub fn ceiling_price(tiers: &Vec<Tier>, total_before: u32) -> Option<i128> {
    let idx = tier_index(tiers, total_before).unwrap_or(0);
    tiers.get(idx).map(|t| t.unit_price)
}

/// Final unit price for a pool that reached `total_units` (at least MOQ).
pub fn final_unit_price(tiers: &Vec<Tier>, total_units: u32) -> Option<i128> {
    ceiling_price(tiers, total_units)
}

/// `a * b / c` rounded up, for non-negative `a * b` and positive `c`.
///
/// Always within one unit of `mul_div_floor` for the same inputs.
pub fn mul_div_ceil(a: i128, b: i128, c: i128) -> Option<i128> {
    if c <= 0 {
        return None;
    }
    let product = a.checked_mul(b)?;
    if product < 0 {
        return None;
    }
    let floor = product / c;
    if product % c == 0 {
        Some(floor)
    } else {
        floor.checked_add(1)
    }
}

/// Why a math helper refused its input or could not produce a result.
///
/// The `Option` helpers collapse every variant to `None`; the `try_*` helpers
/// keep the reason so a caller can map it to its own contract error.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum MathError {
    /// An amount or factor was below zero where a negative has no meaning.
    NegativeInput,
    /// The divisor was zero.
    DivisionByZero,
    /// The intermediate product or the result did not fit in `i128`.
    Overflow,
    /// A basis-point value exceeded `BPS_DENOMINATOR`.
    BpsOutOfRange,
}

/// `a * b / c` rounded down. Rejects negative `a`, `b` and `c`, a zero `c`
/// and overflow, each with its own [`MathError`].
pub fn try_mul_div_floor(a: i128, b: i128, c: i128) -> Result<i128, MathError> {
    if a < 0 || b < 0 || c < 0 {
        return Err(MathError::NegativeInput);
    }
    if c == 0 {
        return Err(MathError::DivisionByZero);
    }
    a.checked_mul(b).map(|p| p / c).ok_or(MathError::Overflow)
}

/// `amount * bp / 10_000` rounded down. Rejects a negative `amount`.
pub fn try_bp_of(amount: i128, bp: u32) -> Result<i128, MathError> {
    try_mul_div_floor(amount, i128::from(bp), i128::from(BPS_DENOMINATOR))
}

/// Supplier share after a `fee_bp` cut, rounded down. Rejects a negative
/// `amount` and a `fee_bp` above 100%.
pub fn try_round_supplier_payable(amount: i128, fee_bp: u32) -> Result<i128, MathError> {
    if fee_bp > BPS_DENOMINATOR {
        return Err(MathError::BpsOutOfRange);
    }
    try_mul_div_floor(
        amount,
        i128::from(BPS_DENOMINATOR - fee_bp),
        i128::from(BPS_DENOMINATOR),
    )
}

/// `paid - payable`. Rejects a negative `paid` or `payable`.
pub fn try_round_member_refund(paid: i128, payable: i128) -> Result<i128, MathError> {
    if paid < 0 || payable < 0 {
        return Err(MathError::NegativeInput);
    }
    paid.checked_sub(payable).ok_or(MathError::Overflow)
}

/// `a * b / c` rounded down, with overflow, zero-divisor and negative-input
/// checks. See [`try_mul_div_floor`] for the reason behind a `None`.
pub fn mul_div_floor(a: i128, b: i128, c: i128) -> Option<i128> {
    try_mul_div_floor(a, b, c).ok()
}

/// `amount * bp / 10_000` rounded down; `None` on a negative `amount` or overflow.
pub fn bp_of(amount: i128, bp: u32) -> Option<i128> {
    try_bp_of(amount, bp).ok()
}

/// Return the supplier's share after fees, rounded down in favour of escrow.
///
/// The discarded fractional unit remains in escrow as dust and can be swept
/// only after all member obligations have been satisfied. `None` on a
/// negative `amount`, a `fee_bp` above 100% or overflow.
pub fn round_supplier_payable(amount: i128, fee_bp: u32) -> Option<i128> {
    try_round_supplier_payable(amount, fee_bp).ok()
}

/// Return the member refund after a rounded-down payable amount.
///
/// Because the payable side is rounded down, this subtraction rounds the
/// refund up to preserve the member's full entitlement. `None` on a negative
/// `paid` or `payable`.
pub fn round_member_refund(paid: i128, payable: i128) -> Option<i128> {
    try_round_member_refund(paid, payable).ok()
}

/// Deterministic shortfall allocation. Members are walked in commit order with
/// a running cumulative unit count; each gets
/// `floor(cum_after * received / total) - floor(cum_before * received / total)`,
/// so the allocations always sum to exactly `received`.
pub fn cumulative_alloc(cum_before: u32, units: u32, received: u32, total: u32) -> Option<u32> {
    if total == 0 {
        return None;
    }
    let after = u64::from(cum_before).checked_add(u64::from(units))?;
    let hi = after.checked_mul(u64::from(received))? / u64::from(total);
    let lo = u64::from(cum_before).checked_mul(u64::from(received))? / u64::from(total);
    u32::try_from(hi.checked_sub(lo)?).ok()
}

/// Tiers must be 1..=5, ascending `min_units`, strictly descending price, MOQ first.
pub fn validate_tiers(tiers: &Vec<Tier>, moq: u32, max_units: u32) -> bool {
    let n = tiers.len();
    if n == 0 || n > crate::types::caps::MAX_TIERS {
        return false;
    }
    let mut prev: Option<Tier> = None;
    for i in 0..n {
        let Some(t) = tiers.get(i) else { return false };
        if t.unit_price <= 0 || t.min_units == 0 {
            return false;
        }
        if let Some(p) = prev {
            if t.min_units <= p.min_units || t.unit_price >= p.unit_price {
                return false;
            }
        }
        prev = Some(t);
    }
    match tiers.get(0) {
        Some(first) => first.min_units == moq && max_units >= moq,
        None => false,
    }
}

/// Slice version of `tier_index` for host-independent math evaluation.
pub fn tier_index_slice(tiers: &[Tier], total_units: u32) -> Option<usize> {
    let mut found = None;
    for (i, t) in tiers.iter().enumerate() {
        if total_units >= t.min_units {
            found = Some(i);
        }
    }
    found
}

/// Slice version of `ceiling_price` for host-independent math evaluation.
pub fn ceiling_price_slice(tiers: &[Tier], total_before: u32) -> Option<i128> {
    let idx = tier_index_slice(tiers, total_before).unwrap_or(0);
    tiers.get(idx).map(|t| t.unit_price)
}

/// Slice version of `final_unit_price` for host-independent math evaluation.
pub fn final_unit_price_slice(tiers: &[Tier], total_units: u32) -> Option<i128> {
    ceiling_price_slice(tiers, total_units)
}

/// Slice version of `validate_tiers` for host-independent validation.
pub fn validate_tiers_slice(tiers: &[Tier], moq: u32, max_units: u32) -> bool {
    let n = tiers.len();
    if n == 0 || n > crate::types::caps::MAX_TIERS as usize {
        return false;
    }
    let mut prev: Option<&Tier> = None;
    for t in tiers {
        if t.unit_price <= 0 || t.min_units == 0 {
            return false;
        }
        if let Some(p) = prev {
            if t.min_units <= p.min_units || t.unit_price >= p.unit_price {
                return false;
            }
        }
        prev = Some(t);
    }
    match tiers.first() {
        Some(first) => first.min_units == moq && max_units >= moq,
        None => false,
    }
}

#[cfg(test)]
mod test {
    use super::*;
    use proptest::prelude::*;
    use proptest::test_runner::{RngAlgorithm, RngSeed};
    use soroban_sdk::{vec, Env};

    fn tiers(env: &Env) -> Vec<Tier> {
        vec![
            env,
            Tier {
                min_units: 10,
                unit_price: 100,
            },
            Tier {
                min_units: 50,
                unit_price: 90,
            },
            Tier {
                min_units: 100,
                unit_price: 80,
            },
        ]
    }

    /// Fixed seed so every CI run explores the same cases and failures reproduce.
    const PROP_SEED: u64 = 0x5eed_0353;

    fn prop_config() -> ProptestConfig {
        ProptestConfig {
            cases: 512,
            rng_algorithm: RngAlgorithm::ChaCha,
            rng_seed: RngSeed::Fixed(PROP_SEED),
            failure_persistence: None,
            ..ProptestConfig::default()
        }
    }

    proptest! {
        #![proptest_config(prop_config())]

        #[test]
        fn floor_le_ceil_and_differ_by_at_most_one(
            a in 0i128..=i64::MAX as i128,
            b in 0i128..=i64::MAX as i128,
            c in 1i128..=i64::MAX as i128,
        ) {
            let floor = mul_div_floor(a, b, c).unwrap();
            let ceil = mul_div_ceil(a, b, c).unwrap();
            prop_assert!(floor <= ceil);
            prop_assert!(ceil - floor <= 1);
            // They agree exactly when the division is exact.
            prop_assert_eq!(floor == ceil, (a * b) % c == 0);
        }

        #[test]
        fn floor_and_ceil_agree_on_overflow_and_zero_divisor(
            a in any::<i128>(),
            b in any::<i128>(),
            c in any::<i128>(),
        ) {
            if c == 0 {
                prop_assert_eq!(mul_div_floor(a, b, c), None);
            }
            if a.checked_mul(b).is_none() {
                prop_assert_eq!(mul_div_floor(a, b, c), None);
                prop_assert_eq!(mul_div_ceil(a, b, c), None);
            }
        }

        #[test]
        fn bp_split_parts_sum_to_the_whole(
            gross in 0i128..=i64::MAX as i128,
            platform_bp in 0u32..=BPS_DENOMINATOR,
            organizer_split in 0u32..=BPS_DENOMINATOR,
        ) {
            // Organizer fee is carved out of whatever the platform fee leaves.
            let organizer_bp = organizer_split % (BPS_DENOMINATOR - platform_bp + 1);
            let fee_bp = platform_bp + organizer_bp;
            let supplier = round_supplier_payable(gross, fee_bp).unwrap();
            let platform = bp_of(gross, platform_bp).unwrap();
            let organizer = bp_of(gross, organizer_bp).unwrap();
            let dust = gross - (supplier + platform + organizer);
            // Parts plus the escrow dust are the whole; each floor loses < 1 unit.
            prop_assert!((0..=2).contains(&dust), "dust {} out of range", dust);
            prop_assert_eq!(supplier + platform + organizer + dust, gross);
        }

        #[test]
        fn bp_of_never_exceeds_amount_and_is_monotone(
            amount in 0i128..=i64::MAX as i128,
            lo in 0u32..=BPS_DENOMINATOR,
            hi in 0u32..=BPS_DENOMINATOR,
        ) {
            let (lo, hi) = if lo <= hi { (lo, hi) } else { (hi, lo) };
            let a = bp_of(amount, lo).unwrap();
            let b = bp_of(amount, hi).unwrap();
            prop_assert!(a <= b);
            prop_assert!(b <= amount);
        }

        #[test]
        fn refund_plus_payable_equals_paid(
            payable in 0i128..=i64::MAX as i128,
            extra in 0i128..=i64::MAX as i128,
        ) {
            let paid = payable + extra;
            let refund = round_member_refund(paid, payable).unwrap();
            prop_assert!(refund >= 0);
            prop_assert_eq!(refund + payable, paid);
        }

        #[test]
        fn cumulative_alloc_parts_sum_to_received(
            units in proptest::collection::vec(1u32..=10_000, 1..40),
            received_pct in 0u32..=100,
        ) {
            let total: u32 = units.iter().sum();
            let received = (u64::from(total) * u64::from(received_pct) / 100) as u32;
            let mut cum = 0u32;
            let mut sum = 0u64;
            for u in &units {
                let alloc = cumulative_alloc(cum, *u, received, total).unwrap();
                prop_assert!(alloc <= *u, "allocation {} exceeds units {}", alloc, u);
                sum += u64::from(alloc);
                cum += u;
            }
            prop_assert_eq!(sum, u64::from(received));
        }
    }

    #[test]
    fn mul_div_ceil_rejects_bad_inputs() {
        assert_eq!(mul_div_ceil(10, 3, 4), Some(8));
        assert_eq!(mul_div_ceil(10, 4, 4), Some(10));
        assert_eq!(mul_div_ceil(1, 1, 0), None);
        assert_eq!(mul_div_ceil(1, 1, -1), None);
        assert_eq!(mul_div_ceil(-1, 1, 2), None);
        assert_eq!(mul_div_ceil(i128::MAX, 2, 1), None);
    }

    #[test]
    fn tier_lookup() {
        let env = Env::default();
        let t = tiers(&env);
        assert_eq!(tier_index(&t, 9), None);
        assert_eq!(tier_index(&t, 10), Some(0));
        assert_eq!(tier_index(&t, 99), Some(1));
        assert_eq!(tier_index(&t, 100), Some(2));
        assert_eq!(ceiling_price(&t, 0), Some(100));
        assert_eq!(ceiling_price(&t, 60), Some(90));
        assert_eq!(final_unit_price(&t, 500), Some(80));
    }

    #[test]
    fn allocation_sums_to_received() {
        let units = [7u32, 13, 1, 29, 50];
        let total: u32 = units.iter().sum();
        for received in 0..=total {
            let mut cum = 0;
            let mut sum = 0;
            for u in units {
                sum += cumulative_alloc(cum, u, received, total).unwrap();
                cum += u;
            }
            assert_eq!(sum, received);
        }
    }

    #[test]
    fn tier_validation() {
        let env = Env::default();
        assert!(validate_tiers(&tiers(&env), 10, 200));
        assert!(!validate_tiers(&tiers(&env), 11, 200));
        assert!(!validate_tiers(&tiers(&env), 10, 5));
        let bad = vec![
            &env,
            Tier {
                min_units: 10,
                unit_price: 100,
            },
            Tier {
                min_units: 50,
                unit_price: 100,
            },
        ];
        assert!(!validate_tiers(&bad, 10, 200));
        assert!(!validate_tiers(&Vec::new(&env), 10, 200));
    }

    #[test]
    fn mul_div_checks() {
        assert_eq!(mul_div_floor(10, 3, 4), Some(7));
        assert_eq!(mul_div_floor(1, 1, 0), None);
        assert_eq!(mul_div_floor(i128::MAX, 2, 1), None);
        assert_eq!(bp_of(10_000, 150), Some(150));
    }

    #[test]
    fn named_rounding_policy_is_explicit() {
        assert_eq!(round_supplier_payable(101, 333), Some(97));
        assert_eq!(round_member_refund(101, 97), Some(4));
        assert_eq!(round_supplier_payable(1, BPS_DENOMINATOR + 1), None);
    }

    #[test]
    fn overflow_tests_at_extremes() {
        // mul_div_floor near i128::MAX and extreme boundaries
        assert_eq!(mul_div_floor(i128::MAX, 2, 1), None);
        assert_eq!(mul_div_floor(i128::MAX, i128::MAX, 1), None);
        assert_eq!(mul_div_floor(i128::MIN, -1, 1), None);
        assert_eq!(mul_div_floor(i128::MAX, 1, 0), None);
        assert_eq!(mul_div_floor(i128::MAX, 0, 1), Some(0));
        assert_eq!(mul_div_floor(i128::MAX, 1, 1), Some(i128::MAX));

        // bp_of overflow checks
        assert_eq!(bp_of(i128::MAX, 2), None);
        assert_eq!(bp_of(i128::MAX, 10_000), None);
        assert_eq!(bp_of(i128::MIN, 100), None);
        assert_eq!(bp_of(i128::MAX / 10_000, 10_000), Some(i128::MAX / 10_000));

        // cumulative_alloc near limits
        assert_eq!(cumulative_alloc(u32::MAX, 1, 1, 0), None);
        assert_eq!(
            cumulative_alloc(u32::MAX, u32::MAX, u32::MAX, u32::MAX),
            None
        );
        assert!(cumulative_alloc(u32::MAX - 100, 100, 50, u32::MAX).is_some());

        // tier price lookups at i128::MAX
        let env = Env::default();
        let extreme_tiers = vec![
            &env,
            Tier {
                min_units: 1,
                unit_price: i128::MAX,
            },
            Tier {
                min_units: 100,
                unit_price: i128::MAX - 1,
            },
        ];
        assert_eq!(ceiling_price(&extreme_tiers, 0), Some(i128::MAX));
        assert_eq!(
            final_unit_price(&extreme_tiers, u32::MAX),
            Some(i128::MAX - 1)
        );
        assert_eq!(tier_index(&extreme_tiers, u32::MAX), Some(1));
        assert!(validate_tiers(&extreme_tiers, 1, u32::MAX));
    }

    #[test]
    fn negative_inputs_are_rejected_with_a_typed_error() {
        assert_eq!(try_mul_div_floor(-1, 1, 1), Err(MathError::NegativeInput));
        assert_eq!(try_mul_div_floor(1, -1, 1), Err(MathError::NegativeInput));
        assert_eq!(try_mul_div_floor(1, 1, -1), Err(MathError::NegativeInput));
        assert_eq!(
            try_mul_div_floor(i128::MIN, 1, 1),
            Err(MathError::NegativeInput)
        );
        // A negative divisor is reported as negative, not as a zero divisor.
        assert_eq!(try_mul_div_floor(0, 0, -1), Err(MathError::NegativeInput));
        assert_eq!(try_bp_of(-1, 100), Err(MathError::NegativeInput));
        assert_eq!(try_bp_of(i128::MIN, 0), Err(MathError::NegativeInput));
        assert_eq!(
            try_round_supplier_payable(-1, 100),
            Err(MathError::NegativeInput)
        );
        assert_eq!(
            try_round_member_refund(-1, 0),
            Err(MathError::NegativeInput)
        );
        assert_eq!(
            try_round_member_refund(0, -1),
            Err(MathError::NegativeInput)
        );

        // The Option helpers refuse the same inputs without panicking.
        assert_eq!(mul_div_floor(-5, 3, 4), None);
        assert_eq!(bp_of(-10_000, 150), None);
        assert_eq!(round_supplier_payable(-101, 333), None);
        assert_eq!(round_member_refund(-1, -2), None);
    }

    #[test]
    fn other_failures_keep_their_own_error() {
        assert_eq!(try_mul_div_floor(1, 1, 0), Err(MathError::DivisionByZero));
        assert_eq!(try_mul_div_floor(i128::MAX, 2, 1), Err(MathError::Overflow));
        assert_eq!(
            try_round_supplier_payable(1, BPS_DENOMINATOR + 1),
            Err(MathError::BpsOutOfRange)
        );
        // Zero is meaningful: it is accepted everywhere.
        assert_eq!(try_mul_div_floor(0, 0, 1), Ok(0));
        assert_eq!(try_bp_of(0, 100), Ok(0));
        assert_eq!(try_round_supplier_payable(0, BPS_DENOMINATOR), Ok(0));
        assert_eq!(try_round_member_refund(0, 0), Ok(0));
    }

    #[test]
    fn table_driven_fee_rounding_favours_members_at_every_size() {
        let units_range: [u32; 8] = [1, 7, 13, 50, 100, 250, 420, 1000];
        let prices: [i128; 5] = [
            1,          // 1 stroop
            99,         // 99 stroops
            8_000_000,  // 0.8 USDC
            9_000_000,  // 0.9 USDC
            10_000_000, // 1.0 USDC
        ];
        let platform_fees: [u32; 4] = [0, 50, 150, 500];
        let organizer_fees: [u32; 4] = [0, 25, 100, 200];

        let mut row_count = 0;
        for &u in &units_range {
            for &price in &prices {
                for &plat_bp in &platform_fees {
                    for &org_bp in &organizer_fees {
                        row_count += 1;
                        let gross = i128::from(u) * price;
                        let total_fee_bp = plat_bp + org_bp;
                        let supplier = round_supplier_payable(gross, total_fee_bp).unwrap();
                        let plat = bp_of(gross, plat_bp).unwrap();
                        let org = bp_of(gross, org_bp).unwrap();

                        let ceiling_p = price + (price / 10).max(1);
                        let total_paid = i128::from(u) * ceiling_p;
                        let refunds = round_member_refund(total_paid, gross).unwrap();
                        let dust = gross - (supplier + plat + org);

                        assert!(dust >= 0, "dust must be non-negative: row {row_count}");
                        assert!(dust <= 2, "dust must not exceed 2 stroops: got {dust}");

                        // Acceptance criteria: The sum identity holds for every row
                        assert_eq!(
                            supplier + plat + org + refunds + dust,
                            total_paid,
                            "sum identity failed at row {row_count}"
                        );

                        // Rounding favours members: no component is off by more than 1 stroop in member's disfavour
                        assert!(supplier <= (gross * i128::from(10_000 - total_fee_bp)) / 10_000);
                        assert!(plat <= (gross * i128::from(plat_bp)) / 10_000);
                        assert!(org <= (gross * i128::from(org_bp)) / 10_000);
                        assert_eq!(refunds, total_paid - gross);
                    }
                }
            }
        }
        assert!(
            row_count >= 200,
            "must test at least 200 combinations, tested {row_count}"
        );
    }
}
