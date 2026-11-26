# W7 — Incomplete market: price bounds

## Problem interpretation
Only Bond, A, B trade at (0.96, 0.988, 0.992). Find the arbitrage-free price range of the Crisis Arrow security.

## Mathematical model
Interval for payoff d: {ψ·d : ψ ≫ 0, ψD = s}; endpoints via two LPs (min, max).

## Assumptions
Prices consistent with W3, so ψ₀ = (0.2, 0.38, 0.24, 0.14) is valid.

## Derivation
1. 3 equations, 4 unknowns → ψ = ψ₀ + t·n with Dᵀn = 0.
2. n₁+n₂+n₃+n₄ = 0; 1.8n₁+1.1n₂+0.7n₃+0.3n₄ = 0; 0.9n₁+n₂+1.1n₃+1.2n₄ = 0 → n = (0, 1, −2, 1).
3. ψ = (0.20, 0.38+t, 0.24−2t, 0.14+t).
4. Positivity: t > −0.38, t < 0.12, t > −0.14 → t ∈ (−0.14, 0.12).
5. ψ₄ = 0.14 + t ∈ (0, 0.26).
6. Extremes: t = 0.12 → (0.20, 0.50, 0, 0.26); t = −0.14 → (0.20, 0.24, 0.52, 0). Both reproduce the three prices.
7. True value 0.14 (t = 0) is inside.

## Final answer
Fair-price interval for the Crisis Arrow security: **(0, 0.26)**, open at both ends.

## Exact answer
`interval = (Fraction(0), Fraction(13,50))`, open. Unhedgeable direction n = (0, 1, −2, 1).

## Common mistakes
- Closed interval [0, 0.26]; strict positivity makes it open (LP gives inf/sup).
- Believing every payoff is unpriced: Boom is attainable (n₁ = 0), so ψ₁ = 0.20 is fixed.
- Quoting a spread wider than the band.

## Implementation implications
- `price_bounds(D, s, d)`: min and max of ψ·d over ψ ≥ 0, ψD = s.
- Attainability: d replicable iff d·n = 0 (here d₂ − 2d₃ + d₄ = 0).
- Market maker quotes bid/ask strictly inside the band; UI shows it open.

## Edge cases
- Attainable d: degenerate interval (single price).
- LP infeasible: quotes not arbitrage-free (W6 situation).
- Several unhedgeable dimensions: ψ polytope, still two LPs.
