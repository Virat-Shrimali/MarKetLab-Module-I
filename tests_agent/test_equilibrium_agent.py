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
