# W4 — Replicate the Crisis Arrow security from real assets

## Problem interpretation
Find holdings of (Bond, A, B, C) paying exactly 1 in Crisis and 0 elsewhere; price them.

## Mathematical model
Dθ = e₄, θ = D⁻¹e₄ (5.45); price ⟨s|θ⟩ = ψ₄ (5.46).

## Assumptions
4×4 D invertible (rank 4); quotes s = ψD.

## Derivation
θ = (b, a, β, c):
- Boom: b + 1.8a + 0.9β + 3c = 0
- Normal: b + 1.1a + β + c = 0
- Recession: b + 0.7a + 1.1β = 0
- Crisis: b + 0.3a + 1.2β = 1

1. Recession − Crisis: 0.4a − 0.1β = −1 → β = 4a + 10.
2. Crisis: b = −11 − 5.1a.
3. Boom − Normal: 0.3a − 1 + 2c = 0 → c = (1 − 0.3a)/2.
4. Normal: a-terms cancel → −1 + ½ − 0.15a = 0 → a = −10/3.
5. β = −10/3, b = 6, c = 1.
6. Payoffs: Boom 6−6−3+3 = 0; Normal 6−11/3−10/3+1 = 0; Recession 6−7/3−11/3 = 0; Crisis 6−1−4 = 1 ✓
7. Cost = 5.76 − 6.60 + 0.98 = 0.14 = ψ₄ ✓

## Final answer
θ = (6, −10/3, −10/3, 1), cost 0.14.

## Exact answer
`theta = (6, -10/3, -10/3, 1)`, `cost = Fraction(7,50)`, `D @ theta == (0,0,0,1)`.

## Common mistakes
- Sign slips on short positions.
- Pricing with the wrong state's ψ.
- Expecting small integer positions.

## Implementation implications
Replication tool (rounds 5–8) = `solve(D, e_target)` with cost shown; cost must equal implied ψ (live self-check). Show fractions as 3-decimal values.

## Edge cases
- Near-singular D amplifies rounding: solve exactly or check residual.
- Rounds 9–12 (C delisted): no solution (W7).
- Large offsetting positions are normal, not a bug.
