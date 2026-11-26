# Decisions

| ADR | Decision | Why |
|---|---|---|
| 001 | Python 3.12, NumPy/SciPy/SymPy, FastAPI, SQLModel/SQLite, React+Vite+TS, uv, pytest+Hypothesis, ruff, mypy | Build document section 7 |
| 002 | **Tests before implementation**; stubs are docstring-only so tests fail on the missing function | Tests are the spec (AGENTS.md rule 1) |
| 003 | `Fraction` everywhere that decides an outcome; floats read through their shortest decimal text; LP output rounded then re-verified exactly | Bonus decisions must be exact and auditable |
| 004 | `state_prices` returns psi even when not strictly positive, `None` when no psi exists, raises `IncompleteMarketError` when rank D < states | Positivity is a separate check (W6); inconsistent redundant assets are an arbitrage (W1) |
| 005 | `replicate` returns `None` for unattainable payoffs, never a least-squares portfolio | Replication is only promised for attainable payoffs |
| 006 | Price bounds are open at both ends unless the payoff is attainable (then a single closed point) | psi must be strictly positive (W7) |
| 007 | Wire format is exact fraction strings; log events contain no ids or timestamps inside `events` | Exact replay and cross-run log comparison |
| 008 | `POST /games/{id}/host/advance` drives the clock for hosts and tests | Server owns the clock; tests cannot wait for timers |
| 009 | Equilibrium: log utility exact; general CRRA via `scipy.optimize.root`; incomplete-market equilibrium is a stretch goal (needed before Module 5) | Build document 5.3 |
| 010 | **Resolved (2026-11-26):** a defect shifts exactly **one** price, in every defect round, so that no strictly positive psi exists. W6's two-price quotes are available only as a scripted demo (`quote_override`) | Build document 4.1; protected test `test_a_defect_changes_exactly_one_price_and_always_creates_an_arbitrage`; `game-rules.md` 4.2 (D4); was open, see `handcalc/mismatches.md` #2 |
| 011 | **Resolved (2026-11-26):** `rounds.py` and `market_maker.py` stay in `server/`. Utility and certainty-equivalent maths live in `marketlab_core/equilibrium.py`; the player-types table and belief generator live in `server/rounds.py` | Protected tests import `server.rounds` / `server.market_maker`; `game-rules.md` 7 (D5); was open, see mismatches #10 |
| 012 | No spread on traded assets in Module 1: bid = ask = mid in every round (messages still carry `bid` and `ask`); claims are judged exactly at the posted prices; `post_quotes(spread=...)` keeps its parameter, default 0. The bid-offer lesson of rounds 9-12 is the display-only price range panel (`price_bounds`) | `find_arbitrage` returns portfolios costing exactly 0 at mid, so any spread makes them non-executable; the protected e2e test asserts a valid mid-price claim in round 10. Evidence: `game-rules.md` 4.1 (D7) |
| 013 | Round score = CE(final plan, drawn state) - CE(endowment-only plan, drawn state) + bonus - penalties, in c0 units; CE is the CRRA certainty equivalent with beta = 0.96 (CE = 0 when utility is -inf). Bonus 0.10, penalty 0.01, position cap 50 per asset on trades (claims uncapped) | Raw utility has different units per gamma and is -inf for the Log type in Crisis; CE is in c0 units and preserves each player's ordering. `game-rules.md` 3 and 6 (D8) |
