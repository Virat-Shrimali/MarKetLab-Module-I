# W2 — Replication and basis independence (Book Example 5.3)

## Problem interpretation
Replicate d₄ = (3, 2) in a complete market and price it; show the price is basis-independent.

## Mathematical model
D*θ = d with D* any Ω independent columns; price s₄ = ⟨s*|θ⟩ = ⟨ψ|d⟩ (5.53).

## Assumptions
No arbitrage; complete market.

## Derivation
D = [[1,4,2],[2,0,4]], s = (1,2,2).
1. Basis {1,2}: D* = [[1,4],[2,0]]. 2θ₁ = 2 → θ₁ = 1; 1 + 4θ₂ = 3 → θ₂ = ½. Price = 1·1 + 2·½ = **2**.
2. Basis {2,3}: D* = [[4,2],[0,4]]. 4θ₃ = 2 → θ₃ = ½; 4θ₂ + 1 = 3 → θ₂ = ½. Price = 2·½ + 2·½ = **2**.
3. Cross-check: ψ₁ + 2ψ₂ = 1, 4ψ₁ = 2 → ψ = (½, ¼). Column 3: 2·½ + 4·¼ = 2 = s₃ ✓. ⟨ψ|d₄⟩ = 3/2 + 2/4 = 2 ✓.

## Final answer
θ₄ = (1, ½) on securities 1,2; alternative (½, ½) on securities 2,3; price 2 both ways. ψ = (½, ¼), Σψ = ¾, r = 1/3.

## Exact answer
`theta_12 = (1, 1/2)`, `theta_23 = (1/2, 1/2)`, `price = Fraction(2)`.

## Common mistakes
- Thinking the replicating portfolio is unique (N > Ω gives infinitely many; only the price is unique).
- Pricing with ⟨s| over all columns instead of basis prices ⟨s*|.

## Implementation implications
`replicate(D, d)` returns one portfolio (minimum-norm is a good default); price = s·θ. The Hypothesis test "price independent of basis" generalises this example.

## Edge cases
- d outside column span (incomplete): no exact solution, return price interval (W7).
- Singular chosen basis: detect by rank, choose another.
- Inconsistent s with redundant securities: an arbitrage.
