# W1 — State prices in a complete market (Book Example 5.1)

## Problem interpretation
2 states, 3 securities. Decide completeness, find the state price form ψ if one exists, and decide whether prices admit arbitrage.

## Mathematical model
- Pricing equation: ⟨s| = ⟨ψ|D (5.12)
- Candidate: ⟨ψ| = ⟨s|Dᵀ(DDᵀ)⁻¹ (5.14), only if rank D = Ω
- Verify ψD = s and ψ ≫ 0 (Theorem 5.1)

## Assumptions
Rows = states, columns = securities. Frictionless, one price per security, two dates.

## Derivation
1. D = [[1,3,2],[2,0,4]]. Columns 1,2 independent (det = −6), rank 2 = Ω, so complete.
2. sDᵀ = (11, 10).
3. DDᵀ = [[14,10],[10,20]], det = 180, (DDᵀ)⁻¹ = (1/180)[[20,−10],[−10,14]].
4. ψ = (1/180)(120, 30) = (2/3, 1/6).
5. Verify ψD = (2/3+2/6, 2, 4/3+4/6) = (1, 2, 2) = s ✓
6. ψ ≫ 0, so no arbitrage.

## Final answer
ψ = (2/3, 1/6). Complete and arbitrage-free. Σψ = 5/6, so r = 20%, q = (4/5, 1/5).

## Exact answer
`psi = [Fraction(2,3), Fraction(1,6)]`, `rank(D) == 2`, `all(psi > 0)`, `psi @ D == s`.

## Common mistakes
- Using DᵀD (3×3, singular) instead of DDᵀ.
- Skipping the ψD = s verification (completeness alone does not guarantee ψ exists).
- Mixing row/column orientation.

## Implementation implications
`state_prices(D, s)` returns ψ or `None`. Fractions/SymPy in tests, floats + tolerance in play. Verification is a separate mandatory step.

## Edge cases
- N > Ω: column 3 = 2×column 1, so s₃ must equal 2s₁ = 2 (it does); otherwise no ψ exists.
- ψ with zero/negative entry: arbitrage despite completeness (W6).
- rank D < Ω: DDᵀ singular, ψ not unique (W7).
