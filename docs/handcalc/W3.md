# W3 — MarketLab economy consistency

## Problem interpretation
Check that configured ψ, p, D give the quoted price row, a risk-free rate, valid q and a sensible SDF.

## Mathematical model
s = ψD; 1 + r = 1/Σψ (5.54); q = ψ/Σψ (5.55); M = ψ/p; E[M] = 1/(1+r) (Problem 5.2).

## Assumptions
ψ = (0.20, 0.38, 0.24, 0.14) = (1/5, 19/50, 6/25, 7/50); p = (0.30, 0.45, 0.18, 0.07).

## Derivation
- Bond: 0.20+0.38+0.24+0.14 = 0.960
- A: 0.36+0.418+0.168+0.042 = 0.988
- B: 0.18+0.38+0.264+0.168 = 0.992
- C: 0.60+0.38 = 0.980
- Σψ = 0.96 → 1+r = 25/24, r = 1/24 ≈ 4.17%
- q = (5/24, 19/48, 1/4, 7/48); Σq = (10+19+12+7)/48 = 1
- M = (2/3, 38/45, 4/3, 2); E[M] = Σψ = 0.96 = 1/(1+r) ✓

## Final answer
s = (0.960, 0.988, 0.992, 0.980), r = 1/24, q as above, M rising from 0.667 (Boom) to 2.0 (Crisis).

## Exact answer
`s = (24/25, 247/250, 124/125, 49/50)`, `r = 1/24`, `sum(q) == 1`.

## Common mistakes
- Treating q as real-world p (Crisis: q = 0.146 vs p = 0.07; the gap is the risk premium).
- Computing M = ψ·p instead of ψ/p.

## Implementation implications
Config validator at game start: fail if ψ not strictly positive, p does not sum to 1, or s ≠ ψD. Version ψ, p, D (Module 2 calibrates to them).

## Edge cases
- Load decimals via `Fraction("0.988")`, never `Fraction(0.988)`.
- Any ψ ≤ 0 invalidates q: reject.
- p with zeros makes M undefined: require p ≫ 0.
