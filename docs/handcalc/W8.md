# W8 — Two-agent, two-state equilibrium (log utility)

## Problem interpretation
Two log-utility agents with different beliefs and endowments trade Arrow securities in a complete market. Find ψ and the allocation; verify clearing, equal MRS, Pareto-optimality and the representative agent.

| | Beliefs (B, R) | Endowment (c0; B, R) |
|---|---|---|
| Agent 1 | (0.6, 0.4) | (2; 4, 0) |
| Agent 2 | (0.2, 0.8) | (2; 0, 4) |

## Mathematical model
- U_m = ln c₀ + Σ p_mω ln c_ω, e^(−ρT) = 1.
- FOC: ψ_ω = p_ω·c₀/c_ω → c_ω = p_ω·c₀/ψ_ω.
- Budget 2c₀ = w → c₀ = w/2, c_ω = p_ω·w/(2ψ_ω).
- Wealth w_m = 2 + ψ_B·e_B + ψ_R·e_R.
- Clearing: Σ_m c_ωm = 4 per state.

## Assumptions
Complete market (D = I), frictionless, price-taking.

## Derivation
1. w₁ = 2 + 4ψ_B, w₂ = 2 + 4ψ_R.
2. Boom: [0.6w₁ + 0.2w₂]/(2ψ_B) = 4 → ψ_R = 7ψ_B − 2.
3. Recession: [0.4w₁ + 0.8w₂]/(2ψ_R) = 4 → ψ_R = ½ + ψ_B/3.
4. Equate → (20/3)ψ_B = 5/2 → **ψ_B = 3/8, ψ_R = 5/8**.
5. w₁ = 7/2, w₂ = 9/2.
6. Allocation:

| | c0 | c_Boom | c_Recession |
|---|---|---|---|
| Agent 1 | 7/4 | 14/5 | 28/25 |
| Agent 2 | 9/4 | 6/5 | 72/25 |
| Total | 4 | 4 | 4 |

7. MRS check: Boom 0.6·1.75/2.8 = 0.2·2.25/1.2 = 3/8; Recession 0.4·1.75/1.12 = 0.8·2.25/2.88 = 5/8.
8. Trades (θ = c − e): Agent 1 θ = (−1.2, +1.12); Agent 2 the opposite; Σθ = 0 ✓. Agent 1 net cost 0.375(−1.2) + 0.625(1.12) = 0.25 → c₀ = 1.75 ✓.
9. Pareto/representative agent: λ*_m = 1/c₀m, weights 1/λ*_m = (7/4, 9/4). Welfare FOC gives 3/8 and 5/8 for both agents = ψ. Representative agent reproduces prices; allocation Pareto-optimal (Theorem 5.3).
10. Solver shortcut: ψ_ω·E_ω = (β/(1+β))·Σ_m p_mω·w_m; summing gives Σψ_ω·E_ω = β·E₀ → Σψ = 1, r = 0 ✓.

## Final answer
ψ = (3/8, 5/8), r = 0%, allocation as tabulated.

**Trade direction.** Agent 1 is more optimistic about Boom (0.6 vs risk-neutral q = 0.375), yet she **sells 1.2 Boom claims and buys 1.12 Recession claims**. Her endowment (4, 0) is entirely Boom, and log utility values hedging more than her optimism. Agent 2 does the mirror image.

## Exact answer
`psi = (3/8, 5/8)`, `w = (7/2, 9/2)`, `c1 = (7/4, 14/5, 28/25)`, `c2 = (9/4, 6/5, 72/25)`, `theta1 = (-6/5, 28/25)`, `theta2 = (6/5, -28/25)`.

## Common mistakes
- Treating beliefs as the only trade driver; ignoring endowment hedging.
- Forgetting w_m depends on ψ.
- Clearing only one state market. Use both state equations, with c₀ as numeraire, to pin down ψ.

## Implementation implications
- Log utility: closed-form linear system in ψ. General γ: `scipy.optimize.root`, checked against this case.
- Verification block: clearing in c₀ and states, equal MRS-implied ψ, welfare optimiser from a distant start returns same allocation, Σθ = 0.
- Store allocation as Fractions in the golden fixture.

## Edge cases
- Identical beliefs and endowments: no trade, θ = 0.
- Zero aggregate endowment in a state: ψ undefined, reject config.
- Zero endowment for one agent in a state is fine under log utility.
- Incomplete market: restrict demand to span(D); do not assert Pareto-optimality.
