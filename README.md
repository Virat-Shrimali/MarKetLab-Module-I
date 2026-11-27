# MarketLab Module 1

A teaching game for Chapter 5 of Mazzoni's "A First Course in Quantitative Finance." Players trade Arrow–Debreu securities and real assets, spot arbitrage in defective quotes, and build intuition for state pricing, replication, and log-utility equilibrium.

## Setup

    git clone https://github.com/Virat-Shrimali/MarKetLab-Module-I.git
    cd MarKetLab-Module-I
    uv sync

## Run the server

    uv run uvicorn server.main:app --reload

## Run tests

    uv run pytest                 # 466 tests (283 protected + 183 agent)

## Project layout

    src/marketlab_core/       Core library: economy, pricing, arbitrage, equilibrium
    server/                   FastAPI game server: rounds, market maker, API
    tests/                    Protected spec tests (never edited to pass)
    tests_agent/              Implementation tests written alongside code
    docs/                     Game rules, API contract, decision records

## Docs

- [Game rules](docs/game-rules.md)
- [Decisions](docs/decisions.md)

## License

TBD
