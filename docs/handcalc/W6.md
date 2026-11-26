# W6 — Detect and prove an arbitrage

## Problem interpretation
Quotes (Bond, A, B, C) = (0.96, 0.95, 0.99, 0.98). Decide if arbitrage-free; if not, give a verifiable proof portfolio.

## Mathematical model
- ψ = sD⁻¹; any component ≤ 0 means no strictly positive ψ, hence arbitrage (Theorem 5.1).
- Proof: η with cost ≤ 0, payoffs ≥ 0, at least one strict inequality (5.18).

## Assumptions
D invertible (ψ unique). Single quotes, no spread.

## Derivation
1. ψ = (7/150, 21/25, −1/5, 41/150) ≈ (0.0467, 0.84, −0.2, 0.2733).
2. Verify: Bond 0.96; A 0.084+0.924−0.14+0.082 = 0.95; B 0.042+0.84−0.22+0.328 = 0.99; C 0.14+0.84 = 0.98 ✓
3. ψ₃ < 0 → arbitrage.
4. Replicate the Recession Arrow security (cost ψ₃ = −0.2): θ = D⁻¹e₃ = (−39, 10, 30, −2).
5. Payoffs: Boom −39+18+27−6 = 0; Normal −39+11+30−2 = 0; Recession −39+7+33 = 1; Crisis −39+3+36 = 0.
6. Cost: −37.44 + 9.5 + 29.7 − 1.96 = **−0.20**.
7. Under correct quotes the same θ costs −37.44 + 9.88 + 29.76 − 1.96 = **+0.24 = ψ₃**; rejected (positive cost).

## Final answer
Arbitrage exists. Proof portfolio (−39, 10, 30, −2): cost −0.20, payoff (0, 0, 1, 0).

## Exact answer
`psi = (7/150, 21/25, -1/5, 41/150)`, `cost = Fraction(-1,5)`, `payoff = (0,0,1,0)`; claim valid.

## Common mistakes
- Concluding "no arbitrage" because Σψ looks fine; positivity must hold per component.
- Accepting cost ≤ 0 with all-zero payoffs (needs one strict inequality).
- Float tolerance for the bonus decision.

## Implementation implications
- Checker is exact (`Fraction`), no solver.
- Error messages name the failing condition ("costs +0.24 today", "pays −1 in Recession").
- LP finder (η ∈ [−1,1]) returns a scaled/different vertex; test "LP finds an arbitrage and the exact checker accepts it", not equality with (−39, 10, 30, −2).
- Cap position sizes in-game (arbitrage scales).

## Edge cases
- Cost exactly 0 with a strictly positive payoff is arbitrage.
- Negative cost with all-zero payoff is valid.
- Several negative ψ components: many arbitrage directions.
- A zero ψ component (others positive) is still arbitrage (strictness).
