# ADR 0008: Integer types for pricing

## Status

Accepted.

## Context

Pricing moves real money: USDC amounts, per-unit tier prices, fee rates and dispute
splits. Soroban token amounts are `i128`. Fee and split rates are expressed in basis
points. Floating-point numbers would make rounding depend on the platform and
would make on-chain results hard to reproduce off-chain.

## Decision

1. **Amounts are `i128` in USDC stroops.** USDC has 7 decimals, so 1 USDC is
   10,000,000 stroops. This is the type Soroban token transfers already use, so no
   conversion is needed at the boundary.
2. **Rates are integer basis points.** A rate is an integer out of 10,000, so 10,000
   is 100%. Every rate is validated against that ceiling before use. A split above
   10,000 is rejected (see `docs/pricing-math.md`, dispute amounts).
3. **Division rounds down.** Fees are `floor(payable × bp / 10000)`. Shortfall
   allocations use cumulative floors, `floor((cum + u_i) × R / T) − floor(cum × R / T)`,
   so they always sum exactly to the received amount with no leftover units.
4. **Overflow panics.** Every operation is checked. A product that would overflow
   aborts the whole transaction and leaves state unchanged. Wrapping or saturating
   would silently misstate what a member owes or is owed.
5. **No floating point anywhere in on-chain pricing.** Off-chain tools may display
   floats, but they must not produce values that the contract checks.

## Units and scale

- `i128` holds about 1.7 × 10^38 stroops. That is far above any realistic total
  supply, so the stored amounts cannot overflow in practice.
- The risk is in intermediate products, such as `units × price` and `received × final_price`.
  Those are the operations that use checked arithmetic.

## Consequences

- Any new pricing formula must use checked integer arithmetic and state its rounding
  direction.
- Rounding loss is never silently assigned to a party. The only remainder that can
  stay in escrow is the floor remainder of `RefundPool` shares, which `sweep_dust`
  handles (`docs/pricing-math.md`, dust).
- Cross-repo pricing vectors (600 in the test suite) pin these rules, so a change to
  rounding would break them and show up in review.
