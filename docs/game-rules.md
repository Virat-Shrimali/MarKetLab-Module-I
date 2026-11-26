# MarketLab Module 1 — Game Rules (supplement to the Build Document)

Date: 2026-11-27. Status: **APPROVED by the owner on 2026-11-27 ("accept all")**, pending the owner's review of the diff. Location: `docs/game-rules.md`.

This document fills the gaps the Build Document (19 Nov 2026) leaves open: player generation, spread, defect rules, caps,
trade semantics, scoring. It does **not** override the protected tests: where this document and `tests/` disagree, the
tests win and this document is wrong.

**Provenance tags:** `[BD §x]` stated in the Build Document · `[BOOK p.x]` stated in Mazzoni ch. 5 · `[DECIDED]`
chosen by the owner in this project · `[NEW]` proposed here, needs owner approval · `[VERIFIED]` computed in exact
arithmetic or by running the code while writing this document · `[OPEN]` unresolved.

---

## 1. Units and conventions

- Everything is measured in units of today's consumption, c0. Prices, payoffs, wealth and state prices are all in c0 units
  `[BOOK p.81–82]`, so bonus, penalty and score are in c0 units too `[NEW]`.
- Every player starts each round with **cash today e0 = 2** `[BD §3.3]` and a state endowment `e = (e1..e4)` by type.
- After a trade θ: consumption today `c0 = e0 − s·θ`; consumption in state ω `c_ω = e_ω + (Dθ)_ω`.
- All amounts are exact `Fraction`s; the UI shows three decimals `[AGENTS.md rule 6]`.

## 2. Player types

### 2.1 Table `[BD §3.3]`

| Type | γ | Endowment (c0; Boom, Normal, Recession, Crisis) | Belief tilt versus true p |
|---|---|---|---|
| Cautious | 4 | 2; 1, 1, 1, 1 | Overweights Recession and Crisis by up to 5 pp |
| Balanced | 2 | 2; 1.5, 1, 0.8, 0.5 | Near true p |
| Aggressive | 0.5 | 2; 3, 1, 0.3, 0 | Overweights Boom by up to 5 pp |
| Log | 1 | 2; 1, 2, 1, 0 | Random tilt |

CRRA utility: `u(c) = c^(1−γ)/(1−γ)`, with `u = ln c` at γ = 1.

### 2.2 Derived wealth `[VERIFIED]` (state endowments valued at ψ = (0.20, 0.38, 0.24, 0.14))

| Type | State endowment value | Total wealth (with cash 2) |
|---|---|---|
| Cautious | 0.960 | 2.960 |
| Balanced | 0.942 | 2.942 |
| Aggressive | 1.052 | 3.052 |
| Log | 1.200 | 3.200 |

### 2.3 Time preference `[NEW]`
Golden tests and the hand-calculation workbook use β = e^(−ρT) = 1 `[BD §3.3]`. In play use **β = 0.96** `[DECIDED]`. This is
the market's own discount factor: Σψ = 0.96 = 1/(1+r) `[BD §3.1]`, so a player is exactly as patient as the bond. The game's
quoted prices come from the fixed ψ in the config, so β only affects scores and the equilibrium diagnostic, never prices.

### 2.4 Belief generation `[NEW]`, checked on 20,000 seeded draws `[VERIFIED]`
The Build Document says `p_m = normalise(p × (1 + ε_m))` with a small seeded ε_m `[BD §3.3]` but gives no sizes. Use
integer draws from the game's seeded `numpy.random.Generator` so beliefs are exact fractions:

1. For each state draw an integer k uniformly in [−W, W] and set `ε = k/1000`. W = 20 for Cautious, Balanced and
   Aggressive; W = 150 for Log. Set `q = normalise(p × (1 + ε))`.
2. Tilt (Cautious and Aggressive only): draw an integer k uniformly in [0, 40] and set `g = k/1000`.
   - Cautious moves mass g from {Boom, Normal} to {Recession, Crisis}, in proportion to current mass.
   - Aggressive moves mass g from {Normal, Recession, Crisis} to Boom, in proportion to current mass.
3. Reject nothing silently: if any belief is not strictly positive, raise an error (this never happened in 20,000 draws).

Measured over 5,000 draws per type: beliefs always sum to exactly 1 and are strictly positive. The largest single-state
deviation from true p is Balanced 0.95 pp, Cautious 3.35 pp, Aggressive 4.74 pp, Log 6.9 pp, so the "up to 5 pp" limits
in the table hold. When g is small, the noise can mask the tilt direction. That is acceptable.

### 2.5 Two properties of the types you must design around `[VERIFIED]`
- **Log has zero Crisis endowment.** Its no-trade plan has `ln 0 = −∞` utility in Crisis, so raw utility cannot score it.
  Section 6 handles this with a certainty-equivalent score. Aggressive (γ = 0.5) is fine, since `u(0) = 0`.
- A lobby made only of Aggressive and Log players has zero aggregate Crisis endowment, so ψ₄ is undefined in the
  equilibrium diagnostic (mismatches #8). The lobby validator must reject such a lobby.

## 3. Round rules

| Rule | Value | Tag |
|---|---|---|
| Cash budget | `s·θ ≤ e0 = 2` (so consumption today is ≥ 0) | `[BD §4.1]` |
| Position cap | `\|θ_i\| ≤ 50` for every **trade**, every asset, every round (must be ≥ 39: W6 proof portfolio). **Claims are not capped.** | `[DECIDED]` |
| Trade semantics | **Replace**: the last accepted trade is the player's final position for the round | `[DECIDED]` |
| Consumption rule | Reject a trade if consumption today or in **any** state would be **< 0**. Exactly 0 is allowed. | `[DECIDED]` |
| Rounds | **Every round starts fresh** from the type's endowment (cash 2 plus state endowment); round scores add up. "Balance" in `[BD §4.4]` means the running total score. | `[DECIDED]` |
| Claims | A claim is *not* a trade and is **not subject to the position cap**. It is checked exactly (cost ≤ 0, all payoffs ≥ 0, one strict) at the posted prices. First valid claim wins the bonus. An invalid claim costs the penalty. A later valid claim is valid but wins nothing and costs nothing. | `[BD §4.1]`, tests |
| Plain-language errors | A rejected trade names its reason: budget, position limit, or the state where consumption would go negative | `[BD §4.6]` |

Why "< 0" and not "≤ 0": the certainty-equivalent score (section 6) is defined at zero consumption, and Aggressive and
Log types *start* with zero consumption in Crisis, so a "≤ 0" rule would reject every trade by them that does not add Crisis
payoff. The consumption rule never blocks an arbitrage claim, because an arbitrage pays at least 0 in every state.

## 4. Quotes

### 4.1 Spread — **FINAL: no spread on traded assets** `[DECIDED]`

An earlier proposal (judge claims at executable prices, 0.01 spread in rounds 9–12) was withdrawn. Checking it against the
protected tests and the real code showed it cannot work, and the audit of the committed code reproduced the problem:

- `find_arbitrage` returns a portfolio that costs **exactly 0 at the mid price** (the LP's cost constraint is tight).
  With any spread, its executable cost is slightly above 0, so it is rejected, however large the defect. I confirmed this
  in the incomplete market with a 0.01 spread: every shifted price from 0.05 to 0.5 gave a rejected claim `[VERIFIED]`.
- The protected end-to-end test finds its claim with `find_arbitrage` at mid prices and asserts that the round-10 claim is
  valid. With executable-price judging and a spread in round 10, that test fails.
- The two ways out inside the tests are "no spread in the defect round" (which leaks the defect: round 10 would be the only
  round with bid = ask) or "no spread on traded assets in Module 1".

**Rule: in Module 1, bid = ask = mid for all traded assets in every round.** The `quotes_posted` message still carries `bid`
and `ask` in rounds 9–12 `[BD §8.2]`, set equal to mid. `post_quotes(spread=...)` keeps its parameter (the tests use it),
defaulting to 0. Claims are judged at the posted prices.

Where the bid-ask lesson of rounds 9–12 lives instead: the **price range panel** `[BD §4.5]`, **display only in Module 1**
(it shows the band; it does not let players trade the non-tradable security). It shows the arbitrage-free
band for a payoff that cannot be replicated, computed by `price_bounds` (W7: the Crisis Arrow security lies in an open
interval (0, 0.26)) `[BOOK p.96]`. That band *is* the book's bid-offer spread.

Revisit later (a future slice, owner approval and test changes needed): judge at executable prices, which needs a new exact
finder at (bid, ask) in `arbitrage.py` and different end-to-end expectations.

### 4.2 Defect generator (one price, D4) `[DECIDED]`
Defect rounds are 3, 6, 10, kept in config `[BD §4.2]`. A defect shifts **exactly one** price so that no strictly positive ψ
exists. W6's two-price quotes are available only as a scripted demo (`quote_override`).

Algorithm (every loop has a fixed bound, so it cannot run forever):
1. Choose an asset and a direction using the seeded generator.
2. Try shifts `±0.005 × 2^k` for k = 0..8. Accept the first shift where **all** hold: the price stays > 0 (Arrow rounds:
   see below), the exact `is_arbitrage_free` check returns `False`, and `find_arbitrage(D, mid)` returns a portfolio that
   `check_claim` accepts at the posted prices.
3. If a direction never works, try the other direction, then the other assets, in a fixed order.
4. If nothing works, raise a clear error (do not loop and do not post a defect-free quote).
5. Arrow rounds: shifting up never creates an arbitrage, only a price ≤ 0 does. The defect sets one Arrow security's price to
   exactly 0 `[DECIDED]`: the book counts a zero-cost portfolio with a positive payoff as an arbitrage `[BOOK p.83]`, and Problem 5.4
has a zero state price as a case. The finder then returns that Arrow security `[VERIFIED]`.

First working rung of the ladder `[VERIFIED]`:

| Market | Bond | A | B | C |
|---|---|---|---|---|
| Real (Bond, A, B, C) | ±0.01 | ±0.04 | ±0.01 | ±0.16 |
| Incomplete (Bond, A, B) | ±0.02 | +0.16 / −0.08 | ±0.02 | n/a |

Exact windows (shifts that stay arbitrage-free) in the real market `[VERIFIED]`: Bond (−0.0075, +0.0062), A (−0.0240,
+0.0380), B (−0.0080, +0.0095), C (−0.1400, +0.1200). Every asset can be pushed out of its window in at least one direction,
and in both directions except Arrow securities, so the ladder always finds a defect for the W3 economy. A custom config
should be checked by the same routine when it is loaded.

## 5. Hint levels `[BD §4.4]`
Practice shows implied state prices from the start. Standard hides them until the verdict. Hard also hides the completeness
badge. The host picks the level per game.

## 6. Scoring `[NEW]` (the Build Document says "realised utility, plus bonus and penalties")

The book defines utility as expected utility, `U = u(c0) + e^(−ρT) Σ p_ω u(c_ω)` `[BOOK p.80]`. It says nothing about scoring a
drawn state, so "realised" is the owner's design choice, and this document follows it.

**Round score = [CE(final plan, drawn state) − CE(endowment-only plan, drawn state)] + bonus − penalties**, in c0 units.

- `CE` is the *certainty equivalent*: the sure consumption c\* that gives the player the same utility. With
  `y = (u(c0) + β·u(c_ω)) / (1 + β)`:
  - γ = 1: `CE = exp(y)`.
  - γ ≠ 1: `CE = ((1 − γ)·y)^(1/(1 − γ))` (and 0 if the utility is −∞).
  - Zero consumption is allowed. If utility is −∞, then CE = 0.
- Why: raw utility is in different units for different γ and is −∞ for Log in Crisis. CE is in c0 units, finite, never negative,
  and monotone in the player's own utility, so it keeps each player's preference ordering. Subtracting the no-trade baseline
  removes the advantage of a lucky endowment, so players of different types are compared on the *gain from trading*.
- Bonus **0.10**, penalty **0.01** (the 10:1 ratio the test fixtures use), in c0 units `[DECIDED]`. The total game score is the sum
  over the 12 rounds.
- Debrief diagnostics: also show the expected utility of the final plan under the player's own beliefs and under the true
  probabilities (the book's formula with each p). This separates luck from skill.

Check `[VERIFIED]`, β = 0.96, no trade, certainty equivalent by drawn state (Boom, Normal, Recession, Crisis):

| Type | Boom | Normal | Recession | Crisis |
|---|---|---|---|---|
| Cautious | 1.218 | 1.218 | 1.218 | 1.218 |
| Balanced | 1.719 | 1.342 | 1.153 | 0.810 |
| Aggressive | 2.465 | 1.467 | 0.980 | 0.521 |
| Log | 1.424 | 2.000 | 1.424 | 0.000 |

Example `[VERIFIED]`: a Log player buys 0.5 Bond (cost 0.48). CE gain by drawn state: Boom +0.086, Normal −0.061, Recession
+0.086, Crisis +0.882. The trade is insurance: it costs a little in Normal and rescues Crisis.

## 7. Decision record

| ID | Decision | Status |
|---|---|---|
| D4 | One price per defect, in every defect round; W6 only as a scripted demo | `[DECIDED]` |
| D5 | `rounds.py` and `market_maker.py` stay in `server/`; utility and certainty-equivalent maths live in `marketlab_core/equilibrium.py`; types table and belief generator in `server/rounds.py` | `[DECIDED]` |
| D7 | No spread on traded assets in Module 1; bid = ask in messages; band lesson via the price range panel (display only); claims judged at posted prices | `[DECIDED]` |
| D8.1 | Replace semantics for trades | `[DECIDED]` |
| D8.2 | Reject trades with consumption < 0 (zero allowed) | `[DECIDED]` |
| D8.3 | Scores in c0 units via certainty equivalent against the no-trade baseline | `[DECIDED]` |
| D8.4 | Realised outcome per the Build Document, plus expected-utility diagnostics | `[DECIDED]` |
| D8.5 | Position cap 50 per asset on trades; claims uncapped | `[DECIDED]` |
| D8.6 | Player types from `[BD §3.3]`; belief rule from 2.4; rounds start fresh | `[DECIDED]` |
| Constants | β = 0.96, bonus 0.10, penalty 0.01, cap 50, Arrow defect price 0 | `[DECIDED]` |

Suggested `docs/decisions.md` updates (protected file: needs the owner's explicit authorisation in the task): mark ADR-010
resolved (one price); mark ADR-011 resolved (keep in `server/`); add ADR-012 (no spread in Module 1, with the evidence in 4.1);
add ADR-013 (scoring by certainty equivalent versus baseline, β = 0.96).

## 8. Open items

None blocking. Still to confirm during implementation: `[OPEN]` the exact error wording for rejected trades; `[OPEN]` whether the
price range panel gets an API field in a later slice (the API contract and tests are silent).

## 9. What to test (in `tests_agent/`, never in `tests/`)

- Belief generator: exact sum 1, strictly positive, deviation bounds per type, same seed gives the same beliefs.
- `crra_utility` and `certainty_equivalent`: CE of constant consumption c equals c; CE is monotone in consumption; CE = 0 when
  utility is −∞; γ = 1, 0.5, 2, 4 spot values from the table in section 6.
- Defect ladder: always terminates, always returns one shifted price, passes `check_claim` at the posted prices, real and
  incomplete markets and Arrow rounds.
- Consumption rule: a trade that makes any consumption negative is rejected with the state named; exactly 0 is accepted.
- Replace semantics; budget and cap errors in plain words; zero spread in every round.
- Claims above the cap are accepted if valid; trades above the cap are rejected.
- Each round starts from the type's endowment (no carry-over).
- Arrow defect: one Arrow price set to exactly 0, and `find_arbitrage` returns a valid claim.
