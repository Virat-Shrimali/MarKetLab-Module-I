"""Agent-written tests for server/market_maker.py beyond tests/integration/test_game_flow.py.

Covers: the game-rules.md 4.2 first-rung table (real and incomplete markets) through the real
ladder, the Arrow zero-price defect, fixed RNG consumption, bounded termination with DefectError,
and argument validation. The W3 economy is written out so these tests do not read tests/.
"""

from __future__ import annotations

from fractions import Fraction

import numpy as np
import pytest

import server.market_maker as market_maker
from marketlab_core.arbitrage import check_claim, find_arbitrage, is_arbitrage_free
from marketlab_core.economy import Economy, load_economy

F = Fraction
W3 = {
    "states": ["Boom", "Normal", "Recession", "Crisis"],
    "assets": ["Bond", "A", "B", "C"],
    "p": ["0.30", "0.45", "0.18", "0.07"],
    "psi": ["0.20", "0.38", "0.24", "0.14"],
    "D": [
        ["1", "1.8", "0.9", "3.0"],
        ["1", "1.1", "1.0", "1.0"],
        ["1", "0.7", "1.1", "0.0"],
        ["1", "0.3", "1.2", "0.0"],
    ],
}
# game-rules.md 4.2 "first working rung": asset -> (up shift, down shift)
RUNGS_REAL = {
    0: (F(1, 100), F(-1, 100)),
    1: (F(4, 100), F(-4, 100)),
    2: (F(1, 100), F(-1, 100)),
    3: (F(16, 100), F(-16, 100)),
}
RUNGS_INCOMPLETE = {
    0: (F(2, 100), F(-2, 100)),
    1: (F(16, 100), F(-8, 100)),
    2: (F(2, 100), F(-2, 100)),
}


def economy() -> Economy:
    return load_economy(W3)


@pytest.mark.parametrize(
    "assets, rungs",
    [(["Bond", "A", "B", "C"], RUNGS_REAL), (["Bond", "A", "B"], RUNGS_INCOMPLETE)],
)
def test_first_rung_matches_game_rules_table(
    assets: list[str], rungs: dict[int, tuple[Fraction, Fraction]]
) -> None:
    eco = economy().with_assets(assets)
    fair = eco.prices()
    seen: set[tuple[int, int]] = set()
    for seed in range(60):  # enough seeds to hit every (asset, direction) first try
        q = market_maker.post_quotes(eco, np.random.default_rng(seed), defect=True)
        k = q.defect_asset
        assert k is not None
        shift = q.mid[k] - fair[k]
        assert shift in rungs[k], (seed, k, shift)
        seen.add((k, 1 if shift > 0 else -1))
        assert check_claim(eco.D, q.mid, find_arbitrage(eco.D, q.mid)).valid  # type: ignore[arg-type]
    assert seen == {(k, s) for k in rungs for s in (1, -1)}  # every asset and direction exercised


def test_arrow_defect_sets_exactly_one_price_to_zero() -> None:
    eco = economy().arrow_securities()
    for seed in range(20):
        q = market_maker.post_quotes(eco, np.random.default_rng(seed), defect=True)
        k = q.defect_asset
        assert k is not None and q.mid[k] == 0
        assert [m for j, m in enumerate(q.mid) if j != k] == [
            x for j, x in enumerate(eco.psi) if j != k
        ]
        theta = find_arbitrage(eco.D, q.mid)
        assert theta is not None and check_claim(eco.D, q.mid, theta).valid


def test_defect_consumes_exactly_two_draws_and_no_defect_consumes_none() -> None:
    eco = economy()
    rng, ref = np.random.default_rng(11), np.random.default_rng(11)
    market_maker.post_quotes(eco, rng, defect=True)
    ref.integers(0, 4), ref.integers(0, 2)
    assert rng.integers(0, 10**9) == ref.integers(0, 10**9)
    untouched, ref2 = np.random.default_rng(5), np.random.default_rng(5)
    market_maker.post_quotes(eco, untouched)
    market_maker.post_quotes(eco, untouched, override=["1", "1", "1", "1"])
    assert untouched.integers(0, 10**9) == ref2.integers(0, 10**9)


def test_ladder_is_bounded_and_raises_when_no_shift_works(monkeypatch: pytest.MonkeyPatch) -> None:
    # One state, one asset paying 2: any positive price is arbitrage-free (psi = s/2 > 0), and the
    # downward ladder reaches a non-positive price at k = 8, so no defect exists on the ladder.
    eco = load_economy({"states": ["S"], "assets": ["X"], "p": ["1"], "psi": ["1/2"], "D": [["2"]]})
    calls = []
    original = market_maker._is_claimable_defect
    monkeypatch.setattr(
        market_maker, "_is_claimable_defect", lambda e, m: calls.append(m) or original(e, m)
    )
    with pytest.raises(market_maker.DefectError):
        market_maker.post_quotes(eco, np.random.default_rng(0), defect=True)
    assert 0 < len(calls) <= eco.n_assets * 2 * market_maker.LADDER_STEPS


def test_defect_with_spread_keeps_exact_symmetric_quotes() -> None:
    q = market_maker.post_quotes(economy(), np.random.default_rng(3), spread=F(1, 50), defect=True)
    assert all(
        a - b == F(1, 50) and (a + b) / 2 == m for a, b, m in zip(q.ask, q.bid, q.mid, strict=True)
    )
    assert not is_arbitrage_free(economy().D, q.mid)


def test_override_has_no_single_defect_asset() -> None:
    q = market_maker.post_quotes(
        economy(), np.random.default_rng(0), override=["24/25", "19/20", "99/100", "49/50"]
    )
    assert q.defect_asset is None and q.bid == q.ask == q.mid


@pytest.mark.parametrize(
    "kwargs, error",
    [
        ({"spread": F(-1, 100)}, ValueError),
        ({"override": ["1", "1"]}, ValueError),
        ({"override": ["1", "1", "1", "x"]}, ValueError),
        ({"override": ["1", "1", "1", "1"], "defect": True}, ValueError),
    ],
)
def test_invalid_arguments_are_rejected(kwargs: dict[str, object], error: type[Exception]) -> None:
    with pytest.raises(error):
        market_maker.post_quotes(economy(), np.random.default_rng(0), **kwargs)  # type: ignore[arg-type]


def test_wrong_types_are_rejected() -> None:
    with pytest.raises(TypeError):
        market_maker.post_quotes(W3, np.random.default_rng(0))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        market_maker.post_quotes(economy(), 42)  # type: ignore[arg-type]
