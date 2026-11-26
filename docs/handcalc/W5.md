# W5 — Price a new security by replication (call on Stock A, K = 1.0)

## Problem interpretation
Price a call paying max(A − 1, 0) in the complete four-asset market, by replication and by ψ.

## Mathematical model
d = (0.8, 0.1, 0, 0). Dθ = d; price s·θ = ψ·d = E_Q[d]/(1+r).

## Assumptions
Complete, arbitrage-free market with ψ from W3.

## Derivation
1. Recession and Crisis rows: 0.4a − 0.1β = 0 → β = 4a.
2. Crisis: b = −0.3a − 4.8a = −5.1a.
3. Normal: −5.1a + 1.1a + 4a + c = 0.1 → c = 0.1.
4. Boom: −5.1a + 1.8a + 3.6a + 0.3 = 0.8 → a = 5/3.
5. β = 20/3, b = −17/2.
6. Price by ψ: 0.2·0.8 + 0.38·0.1 = 0.198.
7. Price by replication: −8.16 + 1.646667 + 6.613333 + 0.098 = 0.198 ✓
8. Price by q: (5/24·0.8 + 19/48·0.1)/(25/24) = 0.198 ✓

## Final answer
θ = (−17/2, 5/3, 20/3, 1/10); price = 0.198.

## Exact answer
`price = Fraction(99,500)`, `theta = (-17/2, 5/3, 20/3, 1/10)`.

## Common mistakes
- Using −0.3 / −0.7 instead of 0 in Recession/Crisis (call floors at 0).
- Discounting E_p[d] instead of E_Q[d].
- Forgetting 1/(1+r) in the q route.

## Implementation implications
`price_security(d)` returns replication cost and ψ·d and asserts they match. Generic pricer for the replication game.

## Edge cases
- With C delisted, d·(0,1,−2,1) = 0.1 ≠ 0: not attainable. Fair range 0.198 + 0.1t, t ∈ (−0.14, 0.12) → **(0.184, 0.210)** (links to W7).
- Zero payoff prices at 0.
- Strike ≥ max payoff gives the zero security.
