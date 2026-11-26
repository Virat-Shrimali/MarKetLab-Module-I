"""Agent-written tests for arbitrage.py behaviour that tests/unit/test_arbitrage.py does not pin down.

Covers: the exact fallback search (forced by disabling the LP candidate), unbounded price bounds
from extreme rays, zero-payoff states, exact (never rounded) reasons, and input validation.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

import marketlab_core.arbitrage as arbitrage

F = Fraction
W3_D = [
    [1, F("1.8"), F("0.9"), 3],
    [1, F("1.1"), 1, 1],
    [1, F("0.7"), F("1.1"), 0],
    [1, F("0.3"), F("1.2"), 0],
]
W6_QUOTES = (F(24, 25), F(19, 20), F(99, 100), F(49, 50))
W3_S = (F(24, 25), F(247, 250), F(124, 125), F(49, 50))


@pytest.mark.parametrize(
    "D, s",
    [
        (W3_D, W6_QUOTES),
        ([[1, 2, 3], [1, 1, 4]], (1, 2, 3)),  # book Problem 5.4, case 1 (zero state price)
        ([[0], [0]], (-1,)),  # paid to hold a zero payoff
    ],
)
def test_exact_fallback_finds_a_verified_arbitrage_without_the_lp(
    monkeypatch: pytest.MonkeyPatch, D: object, s: object
) -> None:
    monkeypatch.setattr(arbitrage, "_lp_candidate", lambda *args, **kwargs: None)
    theta = arbitrage.find_arbitrage(D, s)
    assert theta is not None and all(type(x) is Fraction and abs(x) <= 1 for x in theta)
    assert arbitrage.check_claim(D, s, theta).valid


def test_fallback_still_returns_none_when_arbitrage_free(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(arbitrage, "_lp_candidate", lambda *args, **kwargs: None)
    assert arbitrage.find_arbitrage(W3_D, W3_S) is None


def test_a_state_where_nothing_pays_does_not_create_an_arbitrage() -> None:
    # State 2 pays zero for every asset: psi_2 is free (an extreme ray), so psi >> 0 exists.
    assert arbitrage.is_arbitrage_free([[1], [0]], (1,)) is True


def test_unbounded_side_is_reported_as_none_and_open() -> None:
    # psi = (1, t) for any t > 0 prices the single asset; the state-2 Arrow security costs t in (0, inf).
    b = arbitrage.price_bounds([[1], [0]], (1,), (0, 1))
    assert b == arbitrage.PriceBounds(lower=F(0), upper=None, lower_open=True, upper_open=True)


def test_bounds_are_exact_fractions_for_w7() -> None:
    D3 = [row[:3] for row in W3_D]
    b = arbitrage.price_bounds(D3, W3_S[:3], (0, 0, 0, 1))
    assert b == arbitrage.PriceBounds(F(0), F(13, 50), True, True)
    assert type(b.lower) is Fraction and type(b.upper) is Fraction


def test_reason_uses_exact_fraction_when_not_a_short_decimal() -> None:
    v = arbitrage.check_claim([[1], [1]], (F(1, 3),), (1,))
    assert v.reason is not None and "+1/3" in v.reason
    tiny = arbitrage.check_claim([[1], [1]], (F(1, 10**30),), (1,))
    assert tiny.reason is not None and "0.000" not in tiny.reason  # never rounded to look like zero


def test_default_state_names_are_one_based() -> None:
    v = arbitrage.check_claim([[1], [-1]], (0,), (1,))
    assert v.failed_conditions == ("payoff:state 2",)


@pytest.mark.parametrize("names", [("Boom",), "BN", ("a", "b", "c")])
def test_state_names_must_match_the_number_of_states(names: object) -> None:
    with pytest.raises(ValueError):
        arbitrage.check_claim([[1], [1]], (1,), (1,), state_names=names)  # type: ignore[arg-type]


@pytest.mark.parametrize("bound", [0, -1, "x", float("nan")])
def test_invalid_bound_is_rejected(bound: object) -> None:
    with pytest.raises((ValueError, TypeError)):
        arbitrage.find_arbitrage(W3_D, W6_QUOTES, bound=bound)


def test_too_many_states_for_exact_enumeration_is_refused() -> None:
    n = arbitrage.MAX_ENUMERATION_STATES + 1
    with pytest.raises(ValueError):
        arbitrage.is_arbitrage_free([[1] for _ in range(n)], (1,))
