# Architecture

## Layers
| Layer | Path | Responsibility | May import |
|---|---|---|---|
| Core | `src/marketlab_core` | economy config, state prices, replication, arbitrage finding/checking, price bounds, equilibrium and its verification | numpy, scipy, sympy, stdlib |
| Game | `server/rounds.py`, `server/market_maker.py` | round rules, quote generation with defects, scoring, game log and replay | core |
| API | `server/main.py` | HTTP + WebSocket translation, input validation, plain-language errors, broadcast | game, core |
| UI | `frontend/` | display and requests; advisory live preview only | API over HTTP/WS |

Dependency direction is one way: UI -> API -> Game -> Core. The core is reused unchanged by Modules 2-5 and by headless agents.

## Core modules
- `economy.py`: exact parsing (`to_fraction`, `to_matrix`), `Economy`, `load_economy` (validates psi >> 0, p >> 0 summing to 1, s = psi D), market variants (`with_assets`, `arrow_securities`).
- `pricing.py`: `state_prices` (eq. 5.14 then mandatory verification), `replicate`, `price_by_*`, risk-free rate, q, SDF, `left_null_space` (unhedgeable directions).
- `arbitrage.py`: `check_claim` (exact, eq. 5.15/5.18), `find_arbitrage` (LP, exact re-verification), `price_bounds` (two LPs, open intervals).
- `equilibrium.py`: log closed form (exact), general CRRA root finder, verification block (clearing, equal MRS, budgets, net trade, Pareto, representative agent).

## Round lifecycle (server owns the clock)
open round (config, quotes, defect if scheduled) -> trade window (trades and claims) -> close -> state draw (seeded, true p) -> settle -> scores/diagnostics -> next round or game over.
Every transition appends a JSON-safe event to the game log; `Game.replay(log)` re-runs the recorded actions from the seed and must reproduce the log exactly.

## Rounds
1-4 Arrow securities, 5-8 real assets (Bond, A, B, C), 9-12 incomplete (Bond, A, B) with a bid-ask spread. Defects in rounds 3, 6, 10 (configurable).
