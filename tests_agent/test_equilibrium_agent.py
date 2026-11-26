"""Agent-written tests for equilibrium.py behaviour that tests/unit/test_equilibrium.py does not pin down.

Covers: the build-document lobby (four types, owner rule: reject zero aggregate endowment in a
state), the mandatory verification of numerical results, the extra trades_match_consumption check,
and argument validation. Data is written out here so these tests stay independent of tests/.
"""

from __future__ import annotations

import dataclasses
from fractions import Fraction

import pytest

import marketlab_core.equilibrium as equilibrium

F = Fraction
P = (F("0.30"), F("0.45"), F("0.18"), F("0.07"))
TYPES = {  # build document 3.3: gamma, state endowments (Boom, Normal, Recession, Crisis); c0 = 2
    "cautious": (F(4), (1, 1, 1, 1)),
    "balanced": (F(2), (F("1.5"), 1, F("0.8"), F("0.5"))),
    "aggressive": (F(1, 2), (3, 1, F("0.3"), 0)),
    "log": (F(1), (1, 2, 1, 0)),
}
W8 = [
    equilibrium.Agent(beliefs=(F(3, 5), F(2, 5)), c0=F(2), endowment=(F(4), F(0))),
    equilibrium.Agent(beliefs=(F(1, 5), F(4, 5)), c0=F(2), endowment=(F(0), F(4))),
]


def agent(kind: str) -> equilibrium.Agent:
    gamma, endowment = TYPES[kind]
    return equilibrium.Agent(beliefs=P, c0=F(2), endowment=endowment, gamma=gamma)


def test_build_document_lobby_with_all_four_types_solves_and_verifies() -> None:
    lobby = [agent(k) for k in TYPES]
    beta = F(95, 100)
    eq = equilibrium.solve_equilibrium(lobby, beta=beta)
    assert all(x > 0 for x in eq.psi)
    assert equilibrium.verify_equilibrium(lobby, eq, beta=beta).ok
    rep = equilibrium.representative_agent_psi(lobby, eq, beta=beta)
    assert all(abs(a - b) < 1e-8 for a, b in zip(rep, eq.psi, strict=True))


def test_lobby_without_crisis_endowment_is_rejected() -> None:
    with pytest.raises(ValueError, match="aggregate endowment"):
        equilibrium.solve_equilibrium([agent("aggressive"), agent("log")])


def test_numerical_result_that_fails_verification_is_not_returned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failing = equilibrium.VerificationReport(True, False, True, True, True, True, False)
    monkeypatch.setattr(equilibrium, "verify_equilibrium", lambda *a, **k: failing)
    with pytest.raises(equilibrium.EquilibriumError):
        equilibrium.solve_equilibrium([agent("cautious"), agent("balanced")], method="root")


def test_root_on_log_agents_is_float_and_verified() -> None:
    eq = equilibrium.solve_equilibrium(W8, method="root")
    assert all(type(x) is float for x in eq.psi)
    assert abs(eq.psi[0] - 0.375) < 1e-12 and abs(eq.psi[1] - 0.625) < 1e-12


def test_portfolios_inconsistent_with_consumption_are_flagged() -> None:
    eq = equilibrium.solve_equilibrium(W8)
    shifted = (
        tuple(x + 1 for x in eq.theta[0]),
        tuple(x - 1 for x in eq.theta[1]),
    )  # still nets to 0
    rep = equilibrium.verify_equilibrium(W8, dataclasses.replace(eq, theta=shifted))
    assert rep.net_trade_zero and not rep.trades_match_consumption and not rep.ok


@pytest.mark.parametrize(
    "kwargs, error",
    [
        ({"method": "newton"}, ValueError),
        ({"beta": 0}, ValueError),
        ({"beta": F(-1, 2)}, ValueError),
        ({"D": [[1, 0, 1], [0, 1, 1]]}, ValueError),  # redundant asset: portfolios not unique
        ({"D": [[1, 0]]}, ValueError),  # wrong number of rows
    ],
)
def test_invalid_arguments_are_rejected(kwargs: dict[str, object], error: type[Exception]) -> None:
    with pytest.raises(error):
        equilibrium.solve_equilibrium(W8, **kwargs)  # type: ignore[arg-type]


def test_agents_must_agree_on_the_number_of_states() -> None:
    other = equilibrium.Agent(beliefs=P, c0=F(1), endowment=(1, 1, 1, 1))
    with pytest.raises(ValueError):
        equilibrium.solve_equilibrium([W8[0], other])


def test_agent_reads_floats_exactly() -> None:
    a = equilibrium.Agent(beliefs=(0.6, 0.4), c0=2, endowment=(4, 0), gamma=0.5)
    assert a.beliefs == (F(3, 5), F(2, 5)) and a.gamma == F(1, 2) and type(a.c0) is Fraction


def test_mrs_rejects_non_positive_consumption() -> None:
    with pytest.raises(ValueError):
        equilibrium.mrs_implied_psi(W8[0], (F(1), F(0), F(1)))


# ------------------------------------------------------------------------------------- scoring
# docs/game-rules.md section 6: beta = 0.96, cash today 2, no trade; values printed to 3 decimals.
BETA_PLAY = F(96, 100)
TABLE_ROUNDING = 5e-4  # the game-rules table is rounded to 3 decimals
FLOAT_REL = 1e-12  # identities that hold exactly in real arithmetic, up to double rounding
CE_TABLE = {
    "cautious": (1.218, 1.218, 1.218, 1.218),
    "balanced": (1.719, 1.342, 1.153, 0.810),
    "aggressive": (2.465, 1.467, 0.980, 0.521),
    "log": (1.424, 2.000, 1.424, 0.000),
}


def test_crra_utility_values_follow_game_rules_form() -> None:
    assert equilibrium.crra_utility(1, 1) == 0.0
    assert equilibrium.crra_utility(2, 2) == -0.5  # u = c^(1-g)/(1-g), no additive constant
    assert equilibrium.crra_utility(4, F(1, 2)) == 4.0
    assert equilibrium.crra_utility(0, F(1, 2)) == 0.0


@pytest.mark.parametrize("gamma", [F(1), F(2), F(4)])
def test_crra_utility_at_zero_is_minus_infinity_for_gamma_at_least_one(gamma: Fraction) -> None:
    assert equilibrium.crra_utility(0, gamma) == float("-inf")


@pytest.mark.parametrize("c, gamma", [(F(-1, 100), F(1)), (-1, F(1, 2)), (1, 0), (1, -1)])
def test_crra_utility_rejects_negative_consumption_and_bad_gamma(c: object, gamma: object) -> None:
    with pytest.raises(ValueError):
        equilibrium.crra_utility(c, gamma)


@pytest.mark.parametrize("kind", list(CE_TABLE))
def test_realised_ce_reproduces_the_game_rules_table(kind: str) -> None:
    gamma, endowment = TYPES[kind]
    for state, want in enumerate(CE_TABLE[kind]):
        got = equilibrium.certainty_equivalent(2, endowment[state], gamma, BETA_PLAY)
        assert type(got) is float
        assert abs(got - want) <= TABLE_ROUNDING, (kind, state, got, want)


def test_realised_ce_gain_of_the_log_insurance_example() -> None:
    """game-rules.md 6: a Log player buys 0.5 Bond at 0.96 (cost 0.48)."""
    gamma, endowment = TYPES["log"]
    want = (0.086, -0.061, 0.086, 0.882)
    for state, w in enumerate(want):
        final = equilibrium.certainty_equivalent(
            2 - F(48, 100), endowment[state] + F(1, 2), gamma, BETA_PLAY
        )
        base = equilibrium.certainty_equivalent(2, endowment[state], gamma, BETA_PLAY)
        assert abs((final - base) - w) <= TABLE_ROUNDING


@pytest.mark.parametrize("gamma", [F(1), F(1, 2), F(2), F(4)])
@pytest.mark.parametrize("beta", [BETA_PLAY, F(1), F(1, 2)])
@pytest.mark.parametrize("c", [F(1, 10), F(1), F(37, 10)])
def test_constant_consumption_has_ce_equal_to_that_consumption(
    gamma: Fraction, beta: Fraction, c: Fraction
) -> None:
    realised = equilibrium.certainty_equivalent(c, c, gamma, beta)
    expected = equilibrium.expected_certainty_equivalent(c, (c,) * 4, P, gamma, beta)
    for got in (realised, expected):
        assert abs(got - float(c)) <= FLOAT_REL * float(c)


@pytest.mark.parametrize("gamma", [F(1), F(1, 2), F(2), F(4)])
def test_realised_ce_is_increasing_in_consumption(gamma: Fraction) -> None:
    values = [equilibrium.certainty_equivalent(2, F(k, 4), gamma, BETA_PLAY) for k in range(1, 12)]
    assert all(a < b for a, b in zip(values, values[1:], strict=False))  # consecutive pairs


@pytest.mark.parametrize("gamma", [F(1), F(2), F(4)])
def test_zero_consumption_gives_ce_exactly_zero_when_utility_is_minus_infinity(
    gamma: Fraction,
) -> None:
    assert equilibrium.certainty_equivalent(2, 0, gamma, BETA_PLAY) == 0.0
    assert equilibrium.certainty_equivalent(0, 1, gamma, BETA_PLAY) == 0.0


def test_zero_consumption_is_finite_and_positive_for_gamma_below_one() -> None:
    ce = equilibrium.certainty_equivalent(2, 0, F(1, 2), BETA_PLAY)
    assert 0.0 < ce < 2.0  # Aggressive in Crisis: 0.521 in the game-rules table


def test_expected_ce_is_zero_when_a_possible_state_has_zero_log_consumption() -> None:
    """Owner's case: Log player, c0 = 8/5, states (8/5, 8/5, 8/5, 0), beliefs (3/8, 1/4, 1/4, 1/8)."""
    got = equilibrium.expected_certainty_equivalent(
        F(8, 5),
        (F(8, 5), F(8, 5), F(8, 5), F(0)),
        (F(3, 8), F(1, 4), F(1, 4), F(1, 8)),
        F(1),
        BETA_PLAY,
    )
    assert got == 0.0


def test_expected_ce_lies_between_the_realised_extremes() -> None:
    gamma, endowment = TYPES["balanced"]
    realised = [equilibrium.certainty_equivalent(2, e, gamma, BETA_PLAY) for e in endowment]
    expected = equilibrium.expected_certainty_equivalent(2, endowment, P, gamma, BETA_PLAY)
    assert min(realised) < expected < max(realised)


@pytest.mark.parametrize(
    "c0, c_state, match",
    [(F(-1, 100), 1, "c0"), (1, F(-1, 100), "c_state")],
)
def test_realised_ce_rejects_negative_consumption_and_names_it(
    c0: object, c_state: object, match: str
) -> None:
    with pytest.raises(ValueError, match=f"negative consumption: {match}"):
        equilibrium.certainty_equivalent(c0, c_state, F(1), BETA_PLAY)


def test_expected_ce_rejects_negative_consumption_and_names_the_state() -> None:
    with pytest.raises(ValueError, match="negative consumption: state 3"):
        equilibrium.expected_certainty_equivalent(1, (1, 1, F(-1, 10), 1), P, F(2), BETA_PLAY)


@pytest.mark.parametrize(
    "beliefs",
    [(F(1, 2), F(1, 2), 0, 0), (F(1, 4), F(1, 4), F(1, 4), F(1, 5)), (F(1, 2), F(1, 2))],
)
def test_expected_ce_rejects_invalid_beliefs(beliefs: tuple[object, ...]) -> None:
    with pytest.raises(ValueError):
        equilibrium.expected_certainty_equivalent(1, (1, 1, 1, 1), beliefs, F(1), BETA_PLAY)


@pytest.mark.parametrize("gamma, beta", [(0, BETA_PLAY), (F(1), 0), (F(1), F(-1, 2))])
def test_ce_rejects_bad_gamma_or_beta(gamma: object, beta: object) -> None:
    with pytest.raises(ValueError):
        equilibrium.certainty_equivalent(1, 1, gamma, beta)
