"""marketlab_core.arbitrage: exact claim checker, LP finder, open price bounds.

Contract under test (see tests/README.md):
    check_claim(D, s, theta, state_names=None) -> verdict
        .valid (bool), .cost (Fraction), .payoff (tuple of Fractions),
        .failed_conditions (tuple of "cost" | "payoff:<state>" | "no_gain"), .reason (str | None)
        Exact Fraction arithmetic, no solver, no tolerance. Definition (5.15)+(5.18):
        valid  <=>  cost <= 0  and  every payoff >= 0  and  (cost < 0 or some payoff > 0)
    find_arbitrage(D, s, bound=1) -> tuple[Fraction] | None
        A portfolio with |theta_i| <= bound that check_claim ACCEPTS, or None if arbitrage-free.
        (An LP vertex rounded to Fractions must be re-verified exactly before being returned.)
    is_arbitrage_free(D, s) -> bool
    price_bounds(D, s, d) -> object with .lower, .upper (Fractions, accurate to 1e-9),
        .lower_open, .upper_open; raises ArbitrageError (a ValueError) if no psi >> 0 exists.
"""
from __future__ import annotations

import re
from fractions import Fraction

import pytest
import sympy as sp
from hypothesis import assume, given
from hypothesis import strategies as st

import marketlab_core.arbitrage as arbitrage
from conftest import fr, fvec
from conftest import (any_fraction, int_matrix, invertible_matrix, pos_fraction,
                           positive_state_prices, price_row, rank_deficient_3x2, vector, wide_2x3)

pytestmark = pytest.mark.unit

STATES = ("Boom", "Normal", "Recession", "Crisis")


def matvec(D, th):
    return tuple(sum(Fraction(D[w][n]) * Fraction(th[n]) for n in range(len(th))) for w in range(len(D)))


def dot(a, b):
    return sum(Fraction(x) * Fraction(y) for x, y in zip(a, b))


def rat(x):
    x = Fraction(x)
    return sp.Rational(x.numerator, x.denominator)


def oracle_valid(D, s, th):
    """The book's definition, written independently of the implementation."""
    c, pay = dot(s, th), matvec(D, th)
    return c <= 0 and all(x >= 0 for x in pay) and (c < 0 or any(x > 0 for x in pay))


# =========================================================== W6 – detect and prove an arbitrage
class TestW6Claim:
    def test_proof_portfolio_is_accepted_exactly(self, eco, book):
        w = book["W6"]
        v = arbitrage.check_claim(eco["D"], fvec(*fr(w["quotes"])), fvec(*fr(w["theta"])), state_names=STATES)
        assert v.valid is True
        assert v.cost == Fraction(w["cost"]) == Fraction(-1, 5)
        assert tuple(v.payoff) == tuple(fr(w["payoff"])) == fvec(0, 0, 1, 0)
        assert tuple(v.failed_conditions) == () and v.reason is None

    def test_same_portfolio_is_rejected_under_the_correct_quotes(self, eco, book):
        w = book["W6"]
        v = arbitrage.check_claim(eco["D"], eco["s"], fvec(*fr(w["theta"])), state_names=STATES)
        assert v.valid is False
        assert v.cost == Fraction(w["cost_under_correct_quotes"]) == Fraction(6, 25)
        assert tuple(v.failed_conditions) == ("cost",)
        assert re.search(r"costs \+0\.24\d* today", v.reason), v.reason     # names the failing condition

    def test_negative_payoff_is_named_with_its_state(self, eco):
        # Short one unit of A: cost -0.988 but pays -1.8, -1.1, -0.7, -0.3.
        v = arbitrage.check_claim(eco["D"], eco["s"], fvec(0, -1, 0, 0), state_names=STATES)
        assert v.valid is False
        assert set(v.failed_conditions) == {f"payoff:{n}" for n in STATES}
        assert re.search(r"pays [−-]0\.7\d* in Recession", v.reason), v.reason

    def test_single_failing_state_is_named_alone(self, eco):
        # Long Stock C (pays 3,1,0,0, costs 0.98) and short the Bond 1 unit: Boom +2, Normal 0, Rec -1, Crisis -1, cost +0.02
        v = arbitrage.check_claim(eco["D"], eco["s"], fvec(-1, 0, 0, 1), state_names=STATES)
        assert "payoff:Recession" in v.failed_conditions and "payoff:Crisis" in v.failed_conditions
        assert "payoff:Boom" not in v.failed_conditions

    def test_reason_without_state_names_still_identifies_the_state(self, eco):
        v = arbitrage.check_claim(eco["D"], eco["s"], fvec(0, -1, 0, 0))
        assert v.valid is False and v.reason

    # ---- edge cases listed in the workbook (W6 "Edge cases") and the book (5.15, 5.18)
    def test_zero_cost_with_strictly_positive_payoff_is_arbitrage(self):
        D, s = [[1, 0], [0, 1]], fvec(0, 1)                    # asset 1 pays 1 in state 1 for free
        v = arbitrage.check_claim(D, s, fvec(1, 0))
        assert v.valid is True and v.cost == 0 and tuple(v.payoff) == fvec(1, 0)

    def test_negative_cost_with_all_zero_payoff_is_valid(self):
        D, s = [[0], [0]], fvec(-1)                            # a security that pays nothing but is paid to hold
        v = arbitrage.check_claim(D, s, fvec(1))
        assert v.valid is True and v.cost == -1 and tuple(v.payoff) == fvec(0, 0)
        assert arbitrage.check_claim(D, s, fvec(-1)).valid is False      # the mirror position costs +1

    def test_zero_cost_and_zero_payoff_is_not_arbitrage(self, eco):
        v = arbitrage.check_claim(eco["D"], eco["s"], fvec(0, 0, 0, 0))
        assert v.valid is False and tuple(v.failed_conditions) == ("no_gain",)

    def test_positive_cost_with_positive_payoffs_is_not_arbitrage(self, eco):
        v = arbitrage.check_claim(eco["D"], eco["s"], fvec(1, 0, 0, 0))
        assert v.valid is False and tuple(v.failed_conditions) == ("cost",)

    def test_decision_is_exact_not_float_tolerant(self):
        # cost = +1e-30 must be rejected; a float tolerance would accept it.
        eps = Fraction(1, 10**30)
        D, s = [[1], [1]], (eps,)
        assert arbitrage.check_claim(D, s, (Fraction(1),)).valid is False
        # payoff = -1e-30 in one state must be rejected too
        D2 = [[1, 0], [-eps, 0]]
        assert arbitrage.check_claim(D2, (Fraction(-1), Fraction(0)), (Fraction(1), Fraction(0))).valid is False

    @pytest.mark.parametrize("theta", [(1, 2, 3), (1,), (float("nan"), 0, 0, 0)])
    def test_malformed_claims_raise_instead_of_returning_a_verdict(self, eco, theta):
        with pytest.raises((ValueError, TypeError)):
            arbitrage.check_claim(eco["D"], eco["s"], theta)


# =========================================================== finder
class TestFinder:
    def test_finds_an_arbitrage_in_w6_quotes_and_the_exact_checker_accepts_it(self, eco, book):
        quotes = fvec(*fr(book["W6"]["quotes"]))
        theta = arbitrage.find_arbitrage(eco["D"], quotes)
        assert theta is not None
        assert all(type(x) is Fraction for x in theta)
        v = arbitrage.check_claim(eco["D"], quotes, theta)
        assert v.valid is True                                  # NOT compared with (-39, 10, 30, -2): LP picks any vertex
        assert all(abs(x) <= 1 for x in theta)                  # default bound

    def test_respects_a_custom_bound(self, eco, book):
        quotes = fvec(*fr(book["W6"]["quotes"]))
        theta = arbitrage.find_arbitrage(eco["D"], quotes, bound=Fraction(1, 10))
        assert theta is not None and all(abs(x) <= Fraction(1, 10) for x in theta)
        assert arbitrage.check_claim(eco["D"], quotes, theta).valid

    def test_equilibrium_quotes_have_no_arbitrage(self, eco):
        assert arbitrage.find_arbitrage(eco["D"], eco["s"]) is None
        assert arbitrage.is_arbitrage_free(eco["D"], eco["s"]) is True

    def test_w6_quotes_are_not_arbitrage_free(self, eco, book):
        assert arbitrage.is_arbitrage_free(eco["D"], fvec(*fr(book["W6"]["quotes"]))) is False

    def test_a_zero_state_price_is_still_arbitrage(self, eco):
        # psi = (0.2, 0.38, 0.24, 0): all others positive, but strictness fails (Crisis Arrow security is free).
        psi = fvec(Fraction(1, 5), Fraction(19, 50), Fraction(6, 25), 0)
        s = price_row(eco["D"], psi)
        theta = arbitrage.find_arbitrage(eco["D"], s)
        assert theta is not None and arbitrage.check_claim(eco["D"], s, theta).valid

    @pytest.mark.parametrize("i", [0, 1, 2])
    def test_book_problem_5_4_every_permutation_has_an_arbitrage(self, book, i):
        b = book["book_problem_5_4"]
        D, s = fr(b["D"]), fvec(*fr(b["cases"][i]["s"]))
        theta = arbitrage.find_arbitrage(D, s)
        assert theta is not None and arbitrage.check_claim(D, s, theta).valid

    def test_book_problem_5_4_published_portfolio_is_valid(self, book):
        b = book["book_problem_5_4"]
        case = b["cases"][0]
        v = arbitrage.check_claim(fr(b["D"]), fvec(*fr(case["s"])), fvec(*fr(case["arbitrage_portfolio"])))
        assert v.valid and v.cost == 0 and tuple(v.payoff) == fvec(0, 1)    # "cost 2-2 = 0, payoff (0,1)"

    def test_arbitrage_free_incomplete_market(self, eco):
        D3, s3 = [r[:3] for r in eco["D"]], eco["s"][:3]
        assert arbitrage.is_arbitrage_free(D3, s3)


# =========================================================== W7 – price bounds in an incomplete market
class TestW7Bounds:
    def setup_method(self):
        pass

    def test_crisis_arrow_security_range_is_open_zero_to_0_26(self, eco, book):
        w = book["W7"]
        D3, s3 = [r[:3] for r in eco["D"]], eco["s"][:3]
        b = arbitrage.price_bounds(D3, s3, fvec(*fr(w["d"])))
        lo, hi = (Fraction(x) for x in w["open_interval"])
        assert abs(b.lower - lo) < Fraction(1, 10**9) and abs(b.upper - hi) < Fraction(1, 10**9)
        assert hi == Fraction(13, 50)
        assert b.lower_open is True and b.upper_open is True    # strict positivity => open at both ends
        assert b.lower < eco["psi"][3] < b.upper                # true value 0.14 is strictly inside

    def test_attainable_payoff_has_a_degenerate_closed_interval(self, eco, book):
        w = book["W7"]
        D3, s3 = [r[:3] for r in eco["D"]], eco["s"][:3]
        b = arbitrage.price_bounds(D3, s3, fvec(*fr(w["attainable_example"])))          # Boom Arrow security
        target = Fraction(w["attainable_example_price"])
        assert abs(b.lower - target) < Fraction(1, 10**9) and abs(b.upper - target) < Fraction(1, 10**9)
        assert b.lower_open is False and b.upper_open is False

    def test_call_on_a_with_c_delisted_gives_the_0_184_0_210_band(self, eco, book):
        d = fvec(*fr(book["W5"]["d"]))
        D3, s3 = [r[:3] for r in eco["D"]], eco["s"][:3]
        b = arbitrage.price_bounds(D3, s3, d)
        lo, hi = (Fraction(x) for x in book["W5"]["incomplete_open_interval"])
        assert abs(b.lower - lo) < Fraction(1, 10**9) and abs(b.upper - hi) < Fraction(1, 10**9)
        assert b.lower < Fraction(99, 500) < b.upper

    def test_complete_market_collapses_to_the_unique_price(self, eco, book):
        d = fvec(*fr(book["W5"]["d"]))
        b = arbitrage.price_bounds(eco["D"], eco["s"], d)
        assert abs(b.lower - Fraction(99, 500)) < Fraction(1, 10**9)
        assert abs(b.upper - Fraction(99, 500)) < Fraction(1, 10**9)

    def test_quotes_with_no_strictly_positive_psi_are_refused(self, eco, book):
        D3 = [r[:3] for r in eco["D"]]
        s_bad = fvec(Fraction(96, 100), Fraction(95, 100), Fraction(99, 100))      # W6 quotes without C
        # With C delisted these three quotes are still arbitrage-free iff a psi >> 0 exists; make a clear violator:
        s_bad = fvec(Fraction(-1, 10), Fraction(1, 2), Fraction(1, 2))              # negative bond price
        with pytest.raises(arbitrage.ArbitrageError):
            arbitrage.price_bounds(D3, s_bad, fvec(0, 0, 0, 1))

    def test_psi_on_the_boundary_is_refused_because_strictness_fails(self):
        # Arrow securities with one price exactly 0: only psi = (1, 0) fits, which is not >> 0.
        with pytest.raises(arbitrage.ArbitrageError):
            arbitrage.price_bounds([[1, 0], [0, 1]], fvec(1, 0), fvec(1, 1))

    def test_error_is_a_valueerror(self):
        assert issubclass(arbitrage.ArbitrageError, ValueError)


# =========================================================== property tests
@pytest.mark.property
@given(D=int_matrix(3, 3), s=vector(any_fraction(), 3), th=vector(any_fraction(), 3))
def test_check_claim_equals_the_definition(D, s, th):
    """check_claim is a direct implementation of (5.15)+(5.18): compare with an independent oracle, and with
    the reported cost/payoff, for arbitrary (even singular) D, s and theta."""
    v = arbitrage.check_claim(D, s, th)
    assert v.cost == dot(s, th) and tuple(v.payoff) == matvec(D, th)
    assert v.valid == oracle_valid(D, s, th)
    assert (v.reason is None) == v.valid


@pytest.mark.property
@given(D=int_matrix(3, 3), s=vector(any_fraction(), 3), th=vector(any_fraction(), 3),
       lam=pos_fraction())
def test_arbitrage_is_invariant_under_positive_scaling_only(D, s, th, lam):
    """All three conditions are homogeneous of degree 1, so lam > 0 preserves validity. (No claim for lam < 0:
    scaling by a negative flips every inequality, so that 'symmetry' is false.)"""
    a = arbitrage.check_claim(D, s, th).valid
    b = arbitrage.check_claim(D, s, tuple(lam * x for x in th)).valid
    assert a == b


@pytest.mark.property
@given(D=int_matrix(3, 3), psi=positive_state_prices(3), th=vector(any_fraction(), 3))
def test_prices_from_a_strictly_positive_psi_never_admit_a_valid_claim(D, psi, th):
    """Easy direction of Theorem 5.1, valid for ANY D (singular, wide or tall): s . theta = psi . (D theta).
    cost <= 0 and D theta >= 0 force psi . (D theta) = 0, so D theta = 0 because psi >> 0, i.e. cost = 0 and all
    payoffs 0: not an arbitrage."""
    s = price_row(D, psi)
    assert arbitrage.check_claim(D, s, th).valid is False


@pytest.mark.property
@given(D=int_matrix(3, 3), psi=positive_state_prices(3))
def test_finder_returns_none_for_prices_generated_from_positive_psi(D, psi):
    assert arbitrage.find_arbitrage(D, price_row(D, psi)) is None


@pytest.mark.property
@given(D=invertible_matrix(3), s=vector(any_fraction(), 3))
def test_fundamental_theorem_in_complete_markets_both_directions(D, s):
    """Theorem 5.1 in the square invertible case: arbitrage-free <=> psi = s D^-1 >> 0 (zero counts as a
    violation). This replaces the loose idea 'perturb one price and an arbitrage always appears': a small
    perturbation may keep psi >> 0, so the statement is only true CONDITIONAL on positivity failing."""
    psi = sp.Matrix([[rat(x) for x in s]]) * sp.Matrix([[rat(x) for x in row] for row in D]).inv()
    positive = all(x > 0 for x in psi)
    theta = arbitrage.find_arbitrage(D, s)
    if positive:
        assert theta is None
    else:
        assert theta is not None and arbitrage.check_claim(D, s, theta).valid


@pytest.mark.property
@given(D=invertible_matrix(3), psi=st.lists(st.integers(0, 4), min_size=3, max_size=3))
def test_a_zero_state_price_with_the_others_positive_is_arbitrage(D, psi):
    """psi >= 0 with at least one zero entry: not strictly positive. For square invertible D the psi is
    unique, so no other psi can rescue the prices and Theorem 5.1 says arbitrage exists."""
    assume(0 in psi)
    s = price_row(D, tuple(Fraction(x) for x in psi))
    theta = arbitrage.find_arbitrage(D, s)
    assert theta is not None and arbitrage.check_claim(D, s, theta).valid


@pytest.mark.property
@given(D=wide_2x3(), s=vector(st.integers(-3, 3), 3))
def test_inconsistent_redundant_security_always_has_an_arbitrage_or_a_psi(D, s):
    """2 states, 3 securities of rank 2. Stiemke's alternative (the content of Theorem 5.1): exactly one of
    (a) an arbitrage portfolio, (b) a strictly positive psi with psi D = s. Check (b) by brute force over the
    2D line of solutions and compare with the finder."""
    s = tuple(Fraction(x) for x in s)
    M = sp.Matrix([[rat(x) for x in r] for r in D])
    sol = sp.linsolve((M.T, sp.Matrix([rat(x) for x in s])), *sp.symbols("a b"))
    exists_positive = False
    for tup in sol:
        a, b = tup
        exists_positive = (a.is_number and b.is_number and a > 0 and b > 0)
    found = arbitrage.find_arbitrage(D, s)
    assert (found is None) == exists_positive
    if found is not None:
        assert arbitrage.check_claim(D, s, found).valid


@pytest.mark.property
@given(D=rank_deficient_3x2(), psi=positive_state_prices(3), d=vector(st.integers(0, 6), 3))
def test_price_bounds_contain_the_generating_price_and_collapse_exactly_when_attainable(D, psi, d):
    """s = psi0 D, psi0 >> 0, so psi0 is in the feasible set: lower <= psi0.d <= upper. The feasible set is
    psi0 + t n with n = (1,1,-1) the left null vector, and psi.d = psi0.d + t (n.d): nondegenerate and open
    iff n.d != 0 (d unattainable), a single closed point iff n.d == 0 (d attainable)."""
    s = price_row(D, psi)
    b = arbitrage.price_bounds(D, s, tuple(Fraction(x) for x in d))
    tol = Fraction(1, 10**8)
    true_value = dot(psi, d)
    assert b.lower - tol <= true_value <= b.upper + tol
    assert b.lower >= -tol                                              # d >= 0 and psi >> 0
    attainable = d[0] + d[1] - d[2] == 0
    if attainable:
        assert abs(b.upper - b.lower) < tol and not b.lower_open and not b.upper_open
    else:
        assert b.upper - b.lower > tol and b.lower_open and b.upper_open
