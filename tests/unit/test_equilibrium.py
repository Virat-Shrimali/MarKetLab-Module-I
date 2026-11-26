"""marketlab_core.equilibrium: log-utility closed form, general-CRRA root finder, verification block.

Contract under test (see tests/README.md):
    Agent(beliefs, c0, endowment, gamma=1)       dataclass
    endowment = state endowments e_m (length Ω)
    solve_equilibrium(agents, D=None, beta=1, method="auto") -> Equilibrium
        D=None means Arrow securities (D = I). method: "auto" | "closed_form" (log only) | "root".
        Equilibrium (a dataclass): psi, wealth (per agent), consumption (per agent: (c0, c_1..c_Ω)),
        theta (per agent: D^-1 (c_states - e)).  Exact Fractions when every gamma == 1, floats otherwise.
        Utility: U = u(c0) + beta * Σ_ω p_ω u(c_ω), u = CRRA (gamma = 1 is ln).
    verify_equilibrium(agents, eq, D=None, beta=1, tol=1e-9) -> report
        .clears_today, .clears_states, .equal_mrs, .net_trade_zero, .budgets_hold, .ok  (all bool)
    mrs_implied_psi(agent, consumption, beta=1) -> psi_ω = beta p_ω u'(c_ω) / u'(c0)
    welfare_weights(agents, eq) -> 1/λ*_m with λ*_m = u'(c0_m)
    welfare_optimum(agents, weights, beta=1, start=None) -> allocation maximising Σ weights_m U_m  (numerical)
    representative_agent_psi(agents, eq, beta=1) -> psi implied by the weighted-welfare agent (numerical)
"""
from __future__ import annotations

import dataclasses
from fractions import Fraction

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

import marketlab_core.equilibrium as equilibrium
from conftest import fr
from conftest import log_agents

pytestmark = pytest.mark.unit

TOL = 1e-8


def w8_agents(book):
    return [equilibrium.Agent(beliefs=tuple(fr(a["beliefs"])), c0=Fraction(a["c0"]),
                              endowment=tuple(fr(a["endowment"]))) for a in book["W8"]["agents"]]


def as_fracs(x):
    return tuple(Fraction(v) for v in x)


# =========================================================== W8 golden
class TestW8:
    def test_state_prices_and_riskfree_rate(self, book):
        eq = equilibrium.solve_equilibrium(w8_agents(book))
        assert tuple(eq.psi) == tuple(fr(book["W8"]["psi"])) == (Fraction(3, 8), Fraction(5, 8))
        assert sum(eq.psi) == 1                                           # r = 0 (e^{-rho T} = 1)

    def test_wealth_allocation_and_trades(self, book):
        w = book["W8"]
        eq = equilibrium.solve_equilibrium(w8_agents(book))
        assert tuple(eq.wealth) == tuple(fr(w["wealth"])) == (Fraction(7, 2), Fraction(9, 2))
        for got, want in zip(eq.consumption, w["consumption"]):
            assert tuple(got) == tuple(fr(want))
        c1, c2 = eq.consumption
        assert tuple(c1) == (Fraction(7, 4), Fraction(14, 5), Fraction(28, 25))
        assert tuple(c2) == (Fraction(9, 4), Fraction(6, 5), Fraction(72, 25))
        for got, want in zip(eq.theta, w["theta"]):
            assert tuple(got) == tuple(fr(want))

    def test_trade_direction_is_hedging_not_optimism(self, book):
        """Agent 1 believes Boom is MORE likely (0.6 vs q = 0.375) yet SELLS Boom claims: her endowment (4, 0)
        is all Boom. (The build document's prose says the opposite
        the workbook and the arithmetic agree.)"""
        eq = equilibrium.solve_equilibrium(w8_agents(book))
        th1 = as_fracs(eq.theta[0])
        assert th1[0] < 0 < th1[1]                                         # sells Boom, buys Recession
        assert as_fracs(eq.theta[1]) == tuple(-x for x in th1)             # agent 2 mirrors

    def test_verification_block_passes(self, book):
        agents = w8_agents(book)
        eq = equilibrium.solve_equilibrium(agents)
        rep = equilibrium.verify_equilibrium(agents, eq)
        assert (rep.clears_today, rep.clears_states, rep.equal_mrs, rep.net_trade_zero, rep.budgets_hold) == (True,) * 5
        assert rep.ok is True

    def test_mrs_implied_state_prices_agree_across_agents(self, book):
        agents = w8_agents(book)
        eq = equilibrium.solve_equilibrium(agents)
        for a, c in zip(agents, eq.consumption):
            assert tuple(equilibrium.mrs_implied_psi(a, c)) == (Fraction(3, 8), Fraction(5, 8))

    def test_welfare_weights_and_representative_agent(self, book):
        w = book["W8"]
        agents = w8_agents(book)
        eq = equilibrium.solve_equilibrium(agents)
        assert tuple(equilibrium.welfare_weights(agents, eq)) == tuple(fr(w["welfare_weights"])) \
            == (Fraction(7, 4), Fraction(9, 4))
        psi_rep = equilibrium.representative_agent_psi(agents, eq)
        assert all(abs(float(a) - float(b)) < 1e-6 for a, b in zip(psi_rep, fr(w["representative_agent_psi"])))

    def test_welfare_optimiser_from_a_distant_start_returns_the_equilibrium_allocation(self, book):
        """Pareto check (Theorem 5.3): the equilibrium allocation maximises Σ (1/λ*_m) U_m."""
        agents = w8_agents(book)
        eq = equilibrium.solve_equilibrium(agents)
        weights = equilibrium.welfare_weights(agents, eq)
        start = [[3.9, 0.1, 0.1], [0.1, 3.9, 3.9]]                         # nearly all to agent 1 today, to 2 in states
        alloc = equilibrium.welfare_optimum(agents, weights, start=start)
        for got, want in zip(alloc, eq.consumption):
            assert all(abs(float(a) - float(b)) < 1e-5 for a, b in zip(got, want))

    def test_root_solver_reproduces_the_closed_form_on_the_log_case(self, book):
        agents = w8_agents(book)
        closed = equilibrium.solve_equilibrium(agents, method="closed_form")
        root = equilibrium.solve_equilibrium(agents, method="root")
        assert all(abs(float(a) - float(b)) < TOL for a, b in zip(closed.psi, root.psi))
        for c_a, c_b in zip(closed.consumption, root.consumption):
            assert all(abs(float(a) - float(b)) < 1e-7 for a, b in zip(c_a, c_b))

    def test_exact_fractions_for_log_utility(self, book):
        eq = equilibrium.solve_equilibrium(w8_agents(book))
        assert all(type(x) is Fraction for x in eq.psi)
        assert all(type(x) is Fraction for c in eq.consumption for x in c)

    def test_trades_through_a_non_identity_payoff_matrix(self, book):
        """With D invertible (complete), theta = D^-1 (c - e) and D theta = c - e. Prices psi are unchanged."""
        agents = w8_agents(book)
        D = [[Fraction(1), Fraction(1)], [Fraction(1), Fraction(2)]]
        eq = equilibrium.solve_equilibrium(agents, D=D)
        assert tuple(eq.psi) == (Fraction(3, 8), Fraction(5, 8))
        for a, c, th in zip(agents, eq.consumption, eq.theta):
            pay = tuple(sum(D[w][n] * Fraction(th[n]) for n in range(2)) for w in range(2))
            assert pay == tuple(Fraction(c[1 + w]) - a.endowment[w] for w in range(2))
        assert all(sum(Fraction(eq.theta[m][n]) for m in range(2)) == 0 for n in range(2))
        assert equilibrium.verify_equilibrium(agents, eq, D=D).ok


# =========================================================== verification block is not vacuous
class TestVerificationDetectsErrors:
    def test_wrong_prices_fail_clearing_and_mrs(self, book):
        agents = w8_agents(book)
        eq = equilibrium.solve_equilibrium(agents)
        bad = dataclasses.replace(eq, psi=(Fraction(1, 2), Fraction(1, 2)))
        rep = equilibrium.verify_equilibrium(agents, bad)
        assert rep.ok is False and rep.equal_mrs is False

    def test_a_consumption_plan_that_does_not_clear_is_flagged(self, book):
        agents = w8_agents(book)
        eq = equilibrium.solve_equilibrium(agents)
        c1 = list(eq.consumption[0])
        c1[1] += Fraction(1, 100)
        bad = dataclasses.replace(eq, consumption=(tuple(c1), eq.consumption[1]))
        rep = equilibrium.verify_equilibrium(agents, bad)
        assert rep.clears_states is False and rep.ok is False

    def test_today_not_clearing_is_flagged(self, book):
        agents = w8_agents(book)
        eq = equilibrium.solve_equilibrium(agents)
        c2 = list(eq.consumption[1])
        c2[0] += Fraction(1, 100)
        bad = dataclasses.replace(eq, consumption=(eq.consumption[0], tuple(c2)))
        rep = equilibrium.verify_equilibrium(agents, bad)
        assert rep.clears_today is False and rep.ok is False

    def test_trades_that_do_not_net_to_zero_are_flagged(self, book):
        agents = w8_agents(book)
        eq = equilibrium.solve_equilibrium(agents)
        th = (tuple(Fraction(x) + Fraction(1, 10) for x in eq.theta[0]), eq.theta[1])
        rep = equilibrium.verify_equilibrium(agents, dataclasses.replace(eq, theta=th))
        assert rep.net_trade_zero is False and rep.ok is False


# =========================================================== configuration edge cases (W8 "Edge cases")
class TestEdgeCases:
    def test_identical_agents_do_not_trade(self):
        a = equilibrium.Agent(beliefs=(Fraction(1, 2), Fraction(1, 2)), c0=Fraction(2), endowment=(Fraction(1), Fraction(3)))
        eq = equilibrium.solve_equilibrium([a, a])
        assert all(Fraction(x) == 0 for th in eq.theta for x in th)

    def test_zero_endowment_for_one_agent_in_a_state_is_fine_for_log_utility(self, book):
        eq = equilibrium.solve_equilibrium(w8_agents(book))                # W8 itself: agent 1 has 0 in Recession
        assert all(x > 0 for x in eq.psi)

    def test_zero_aggregate_endowment_in_a_state_is_rejected(self):
        ag = [equilibrium.Agent(beliefs=(Fraction(1, 2), Fraction(1, 2)), c0=Fraction(1), endowment=(Fraction(2), Fraction(0))),
              equilibrium.Agent(beliefs=(Fraction(1, 2), Fraction(1, 2)), c0=Fraction(1), endowment=(Fraction(1), Fraction(0)))]
        with pytest.raises(ValueError):
            equilibrium.solve_equilibrium(ag)

    @pytest.mark.parametrize("kw", [
        dict(beliefs=(Fraction(1, 2), Fraction(1, 3))),                    # does not sum to 1
        dict(beliefs=(Fraction(1), Fraction(0))),                          # zero belief
        dict(beliefs=(Fraction(3, 2), Fraction(-1, 2))),                   # negative belief
        dict(c0=Fraction(0)),                                              # no wealth today
        dict(gamma=0),                                                     # not risk-averse CRRA
        dict(endowment=(Fraction(1),)),                                    # wrong length
        dict(endowment=(Fraction(-1), Fraction(2))),                       # negative endowment
    ])
    def test_invalid_agents_are_rejected(self, kw):
        base = dict(beliefs=(Fraction(1, 2), Fraction(1, 2)), c0=Fraction(1), endowment=(Fraction(1), Fraction(1)), gamma=1)
        good = dict(base)
        base.update(kw)
        with pytest.raises(ValueError):          # raised at construction or at solve time, either is fine
            equilibrium.solve_equilibrium([equilibrium.Agent(**base), equilibrium.Agent(**good)])

    def test_closed_form_refuses_non_log_agents(self):
        a = equilibrium.Agent(beliefs=(Fraction(1, 2), Fraction(1, 2)), c0=Fraction(1), endowment=(Fraction(1), Fraction(1)), gamma=2)
        with pytest.raises(ValueError):
            equilibrium.solve_equilibrium([a, a], method="closed_form")

    def test_singular_payoff_matrix_is_not_silently_solved(self, book):
        with pytest.raises((ValueError, NotImplementedError)):
            equilibrium.solve_equilibrium(w8_agents(book), D=[[1, 1], [1, 1]])

    @pytest.mark.skip(reason="Stretch goal (build doc 5.3): incomplete-market equilibrium with demand restricted to "
                             "span(D); needed before Module 5. Do NOT assert Pareto-optimality there (Thm 5.3 is complete-market only).")
    def test_incomplete_market_equilibrium_placeholder(self):
        raise AssertionError("define when the stretch goal starts")


# =========================================================== general CRRA (numerical)
class TestGeneralCRRA:
    """Cautious (γ=4) and Balanced (γ=2) types from the build doc, 4 states, Arrow securities, beta < 1."""

    @staticmethod
    def agents():
        p1 = tuple(map(Fraction, ("3/10", "9/20", "9/50", "7/100")))
        p2 = tuple(map(Fraction, ("27/100", "9/20", "1/5", "2/25")))
        return [equilibrium.Agent(beliefs=p1, c0=Fraction(2), endowment=tuple(Fraction(1) for _ in range(4)), gamma=4),
                equilibrium.Agent(beliefs=p2, c0=Fraction(2), endowment=(Fraction(3, 2), Fraction(1), Fraction(4, 5), Fraction(1, 2)), gamma=2)]

    def test_clearing_budgets_and_equal_mrs_hold_numerically(self):
        ag = self.agents()
        eq = equilibrium.solve_equilibrium(ag, beta=Fraction(95, 100), method="root")
        assert all(float(x) > 0 for x in eq.psi)
        rep = equilibrium.verify_equilibrium(ag, eq, beta=Fraction(95, 100), tol=1e-8)
        assert rep.ok, rep
        for a, c in zip(ag, eq.consumption):
            assert all(abs(float(x) - float(y)) < 1e-7 for x, y in zip(equilibrium.mrs_implied_psi(a, c, beta=Fraction(95, 100)), eq.psi))

    def test_pareto_and_representative_agent_checks_hold(self):
        ag = self.agents()
        beta = Fraction(95, 100)
        eq = equilibrium.solve_equilibrium(ag, beta=beta, method="root")
        w = equilibrium.welfare_weights(ag, eq)
        alloc = equilibrium.welfare_optimum(ag, w, beta=beta)
        for got, want in zip(alloc, eq.consumption):
            assert all(abs(float(a) - float(b)) < 1e-4 for a, b in zip(got, want))
        psi_rep = equilibrium.representative_agent_psi(ag, eq, beta=beta)
        assert all(abs(float(a) - float(b)) < 1e-5 for a, b in zip(psi_rep, eq.psi))


# =========================================================== property tests (log utility, closed form)
BETA = st.sampled_from([Fraction(1), Fraction(1, 2), Fraction(9, 10)])


def build(draws):
    return [equilibrium.Agent(beliefs=a["beliefs"], c0=a["c0"], endowment=a["endowment"]) for a in draws]


@pytest.mark.property
@given(draws=log_agents(2), beta=BETA)
def test_clearing_budget_and_equal_mrs_hold_exactly(draws, beta):
    """Log utility, Arrow securities, aggregate endowment > 0 per state, c0 endowment >= 1 per agent (so wealth > 0):
    the linear system psi_ω E_ω = β/(1+β) Σ_m p_mω w_m has a strictly positive solution. Everything is rational,
    so we assert exact equalities, not tolerances."""
    agents = build(draws)
    eq = equilibrium.solve_equilibrium(agents, beta=beta)
    n = len(eq.psi)
    assert all(x > 0 for x in eq.psi)
    E0 = sum(a.c0 for a in agents)
    assert sum(Fraction(c[0]) for c in eq.consumption) == E0                                   # clears today
    for w in range(n):
        assert sum(Fraction(c[1 + w]) for c in eq.consumption) == sum(a.endowment[w] for a in agents)   # clears state w
    for a, c, wealth in zip(agents, eq.consumption, eq.wealth):
        assert wealth == a.c0 + sum(Fraction(eq.psi[w]) * a.endowment[w] for w in range(n))     # w_m = e0 + psi . e
        assert Fraction(c[0]) + sum(Fraction(eq.psi[w]) * Fraction(c[1 + w]) for w in range(n)) == wealth   # budget
        assert tuple(equilibrium.mrs_implied_psi(a, c, beta=beta)) == tuple(eq.psi)             # equal MRS
    for k in range(n):
        assert sum(Fraction(th[k]) for th in eq.theta) == 0                                    # Σθ = 0 (5.33)
    assert equilibrium.verify_equilibrium(agents, eq, beta=beta).ok


@pytest.mark.property
@given(draws=log_agents(3), beta=BETA)
def test_value_of_aggregate_state_endowment_equals_beta_times_aggregate_c0(draws, beta):
    """Sum the state-clearing equations for log utility: Σ_ω ψ_ω E_ω = β E0 (shown in workbook W8 step 10).
    Valid only for log utility with a common β. It does NOT imply Σψ = 1 in general: W8 has r = 0 only because
    E_ω = E0 = 4 in every state."""
    agents = build(draws)
    eq = equilibrium.solve_equilibrium(agents, beta=beta)
    E = [sum(a.endowment[w] for a in agents) for w in range(3)]
    assert sum(Fraction(eq.psi[w]) * E[w] for w in range(3)) == beta * sum(a.c0 for a in agents)


@pytest.mark.property
@given(draws=log_agents(2), beta=BETA)
def test_representative_agent_reproduces_prices_in_closed_form(draws, beta):
    """Log: FOC c_ωm = β p_mω c0_m / ψ_ω summed over agents gives ψ_ω = β p̄_ω E0 / E_ω with
    p̄_ω = Σ_m c0_m p_mω / Σ_m c0_m (belief average with weights = c0 = 1/λ*). Exact identity (W8: (3/8, 5/8))."""
    agents = build(draws)
    eq = equilibrium.solve_equilibrium(agents, beta=beta)
    c0 = [Fraction(c[0]) for c in eq.consumption]
    E0 = sum(c0)
    for w in range(2):
        E_w = sum(a.endowment[w] for a in agents)
        pbar = sum(c0[m] * agents[m].beliefs[w] for m in range(2)) / E0
        assert Fraction(eq.psi[w]) == beta * pbar * E0 / E_w
    assert tuple(equilibrium.welfare_weights(agents, eq)) == tuple(c0)


@pytest.mark.property
@given(draws=log_agents(2))
def test_agent_order_does_not_matter(draws):
    """Symmetry: permuting agents permutes the allocation and leaves the prices unchanged."""
    a = build(draws)
    eq1 = equilibrium.solve_equilibrium(a)
    eq2 = equilibrium.solve_equilibrium(list(reversed(a)))
    assert tuple(eq1.psi) == tuple(eq2.psi)
    assert [tuple(c) for c in eq1.consumption] == [tuple(c) for c in reversed(eq2.consumption)]


@pytest.mark.property
@given(draws=log_agents(2, n_agents=1), copies=st.integers(2, 4))
def test_identical_agents_never_trade(draws, copies):
    """Replicating one agent leaves each with the average endowment
    with equal beliefs and endowments the
    equilibrium has θ = 0 for everyone (W8 edge case)."""
    a = equilibrium.Agent(beliefs=draws[0]["beliefs"], c0=draws[0]["c0"], endowment=draws[0]["endowment"])
    assume(all(x > 0 for x in a.endowment))
    eq = equilibrium.solve_equilibrium([a] * copies)
    assert all(Fraction(x) == 0 for th in eq.theta for x in th)
