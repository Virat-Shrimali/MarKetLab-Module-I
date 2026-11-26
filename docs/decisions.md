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
| 010 | **Open:** may a defect move more than one price? (W6 does) | See `handcalc/mismatches.md` #2 |
| 011 | **Open:** keep `rounds.py` / `market_maker.py` in `server/` or move to `marketlab_core`? | Module 5 headless agents; see mismatches #10 |
