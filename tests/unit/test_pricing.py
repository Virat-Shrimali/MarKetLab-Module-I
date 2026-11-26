"""marketlab_core.pricing: state prices, replication, completeness, risk-neutral quantities.

Contract under test (see tests/README.md). All results are exact Fractions.
    payoff(D, theta)              D theta              (ValueError on shape mismatch)
    cost(s, theta)                s . theta
    rank(D), is_complete(D)       exact rank; complete <=> rank == number of states
    state_prices(D, s)            unique psi with psi D = s  (complete market), else
                                    None                   if no psi solves psi D = s (inconsistent redundant assets)
                                    raises IncompleteMarketError  if rank(D) < #states (psi not unique)
                                  psi is returned even if it is not strictly positive: positivity is a separate check
    left_null_space(D)            basis of {n : n D = 0} = unhedgeable directions
    replicate(D, d, columns=None) theta with D theta = d, or None if d is not attainable.
                                  columns=(i, j, ...) restricts to that basis (zeros elsewhere); ValueError if singular.
    price_by_replication(D, s, d) cost of replicating d; raises NotAttainableError if not attainable
    price_by_state_prices(psi, d) psi . d
    price_by_risk_neutral(q, r, d) E_Q[d] / (1 + r)
    price_security(D, s, d)       object with .replication_cost and .state_price_value (complete markets)
    risk_free_rate(psi)           1/sum(psi) - 1           (ValueError unless sum(psi) > 0)
    risk_neutral_probabilities(psi)  psi / sum(psi)        (ValueError unless psi >> 0)
    sdf(psi, p)                   psi / p                  (ValueError unless p >> 0)
"""
from __future__ import annotations

from fractions import Fraction

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

import marketlab_core.pricing as pricing
from conftest import fr, fvec
from conftest import (any_fraction, invertible_matrix, positive_state_prices, price_row,
                           rank_deficient_3x2, small_int, vector, wide_2x3)

pytestmark = pytest.mark.unit


# independent oracles: plain-Python definitions, no dependence on the code under test
def matvec(D, th):
    return tuple(sum(Fraction(D[w][n]) * Fraction(th[n]) for n in range(len(th))) for w in range(len(D)))


def dot(a, b):
    return sum(Fraction(x) * Fraction(y) for x, y in zip(a, b))


def vecmat(psi, D):
    return tuple(sum(Fraction(psi[w]) * Fraction(D[w][n]) for w in range(len(D))) for n in range(len(D[0])))


def unit(i, n):
    return tuple(Fraction(int(k == i)) for k in range(n))


# =========================================================== W1 – Book Example 5.1
class TestW1StatePrices:
    def test_psi(self, book):
        w = book["W1"]
        D, s = fr(w["D"]), fvec(*fr(w["s"]))
        psi = pricing.state_prices(D, s)
        assert tuple(psi) == tuple(fr(w["psi"])) == (Fraction(2, 3), Fraction(1, 6))
        assert vecmat(psi, D) == s                                  # the mandatory verification step
        assert all(x > 0 for x in psi)                              # strictly positive: no arbitrage

    def test_complete_with_rank_equal_to_states(self, book):
        D = fr(book["W1"]["D"])
        assert pricing.rank(D) == 2 and pricing.is_complete(D)

    def test_riskfree_rate_and_risk_neutral_probabilities(self, book):
        w = book["W1"]
        psi = fr(w["psi"])
        assert pricing.risk_free_rate(psi) == Fraction(1, 5)        # Σψ = 5/6, r = 20%
        assert tuple(pricing.risk_neutral_probabilities(psi)) == tuple(fr(w["q"]))

    def test_redundant_security_priced_inconsistently_has_no_state_price(self, book):
        # Column 3 = 2 x column 1, so s3 must equal 2 s1 = 2. With s3 = 3 no psi can exist.
        D = fr(book["W1"]["D"])
        assert pricing.state_prices(D, fvec(1, 2, 3)) is None

    def test_rank_deficient_market_has_no_unique_psi(self):
        with pytest.raises(pricing.IncompleteMarketError):
            pricing.state_prices([[1, 2], [2, 4]], fvec(1, 2))      # rank 1 < 2 states


# =========================================================== W2 – Book Example 5.3
class TestW2Replication:
    def test_basis_12_and_basis_23_give_different_portfolios_same_price(self, book):
        w = book["W2"]
        D, s, d = fr(w["D"]), fvec(*fr(w["s"])), fvec(*fr(w["d"]))
        a = pricing.replicate(D, d, columns=tuple(w["columns_a"]))
        b = pricing.replicate(D, d, columns=tuple(w["columns_b"]))
        assert tuple(a) == tuple(fr(w["theta_a"])) == fvec(1, Fraction(1, 2), 0)
        assert tuple(b) == tuple(fr(w["theta_b"])) == fvec(0, Fraction(1, 2), Fraction(1, 2))
        assert a != b
        assert dot(s, a) == dot(s, b) == Fraction(w["price"]) == 2

    def test_psi_and_all_price_routes_agree(self, book):
        w = book["W2"]
        D, s, d = fr(w["D"]), fvec(*fr(w["s"])), fvec(*fr(w["d"]))
        psi = pricing.state_prices(D, s)
        assert tuple(psi) == tuple(fr(w["psi"])) == (Fraction(1, 2), Fraction(1, 4))
        assert pricing.price_by_state_prices(psi, d) == 2
        assert pricing.price_by_replication(D, s, d) == 2
        assert pricing.risk_free_rate(psi) == Fraction(1, 3)

    def test_without_a_basis_any_exact_solution_is_accepted(self, book):
        # N > Ω gives infinitely many replicating portfolios; only the price is unique.
        w = book["W2"]
        D, d = fr(w["D"]), fvec(*fr(w["d"]))
        theta = pricing.replicate(D, d)
        assert matvec(D, theta) == d

    def test_singular_basis_is_detected(self, book):
        D, d = fr(book["W2"]["D"]), fvec(3, 2)
        with pytest.raises(ValueError):
            pricing.replicate(D, d, columns=(0, 2))                  # columns 1 and 3 are parallel


# =========================================================== W3 – the MarketLab economy
class TestW3Economy:
    def test_psi_is_recovered_from_D_and_s(self, eco):
        psi = pricing.state_prices(eco["D"], eco["s"])
        assert tuple(psi) == eco["psi"]

    def test_riskfree_q_and_sdf(self, eco):
        assert pricing.risk_free_rate(eco["psi"]) == Fraction(1, 24)
        q = pricing.risk_neutral_probabilities(eco["psi"])
        assert tuple(q) == eco["q"] and sum(q) == 1
        M = pricing.sdf(eco["psi"], eco["p"])
        assert tuple(M) == eco["sdf"]
        assert dot(eco["p"], M) == sum(eco["psi"]) == 1 / (1 + eco["r"])      # E[M] = 1/(1+r)
        assert list(M) == sorted(M)                                           # SDF rises as states worsen

    def test_q_is_not_the_real_world_probability(self, eco):
        q = pricing.risk_neutral_probabilities(eco["psi"])
        assert q[3] != eco["p"][3]                                            # Crisis: 7/48 vs 7/100

    @pytest.mark.parametrize("psi", [(0, 1, 1, 1), (-1, 2, 1, 1)])
    def test_nonpositive_psi_invalidates_q(self, psi):
        with pytest.raises(ValueError):
            pricing.risk_neutral_probabilities(fvec(*psi))

    def test_nonpositive_sum_invalidates_rate(self):
        with pytest.raises(ValueError):
            pricing.risk_free_rate(fvec(1, -1))

    def test_sdf_needs_strictly_positive_p(self, eco):
        with pytest.raises(ValueError):
            pricing.sdf(eco["psi"], fvec(Fraction(1, 2), Fraction(1, 2), 0, 0))

    def test_decimal_inputs_as_floats_or_strings_give_the_same_exact_answer(self, eco, book):
        d = unit(3, 4)
        want = tuple(fr(book["W4"]["theta"]))
        as_float = [[float(x) for x in row] for row in eco["D"]]
        as_str = [[str(x) for x in row] for row in eco["D"]]
        assert tuple(pricing.replicate(as_float, d)) == want
        assert tuple(pricing.replicate(as_str, d)) == want


# =========================================================== W4 – replicate the Crisis Arrow security
class TestW4CrisisArrow:
    def test_theta_and_cost(self, eco, book):
        w = book["W4"]
        d = tuple(fr(w["d"]))
        theta = pricing.replicate(eco["D"], d)
        assert tuple(theta) == tuple(fr(w["theta"])) == fvec(6, Fraction(-10, 3), Fraction(-10, 3), 1)
        assert matvec(eco["D"], theta) == d
        assert dot(eco["s"], theta) == Fraction(w["cost"]) == Fraction(7, 50)
        assert pricing.price_by_replication(eco["D"], eco["s"], d) == eco["psi"][3]   # cost == implied psi


# =========================================================== W5 – price a new security
class TestW5Call:
    def test_three_price_routes_agree(self, eco, book):
        w = book["W5"]
        d = tuple(fr(w["d"]))
        want = Fraction(w["price"])
        assert want == Fraction(99, 500)
        theta = pricing.replicate(eco["D"], d)
        assert tuple(theta) == tuple(fr(w["theta"]))
        assert pricing.price_by_replication(eco["D"], eco["s"], d) == want
        assert pricing.price_by_state_prices(eco["psi"], d) == want
        q = pricing.risk_neutral_probabilities(eco["psi"])
        assert pricing.price_by_risk_neutral(q, pricing.risk_free_rate(eco["psi"]), d) == want

    def test_price_security_returns_both_routes_and_they_match(self, eco, book):
        d = tuple(fr(book["W5"]["d"]))
        res = pricing.price_security(eco["D"], eco["s"], d)
        assert res.replication_cost == res.state_price_value == Fraction(99, 500)

    def test_zero_payoff_prices_at_zero(self, eco):
        assert pricing.price_by_replication(eco["D"], eco["s"], fvec(0, 0, 0, 0)) == 0

    def test_call_is_not_attainable_once_stock_c_is_delisted(self, eco, book):
        D3 = [row[:3] for row in eco["D"]]
        s3 = eco["s"][:3]
        d = tuple(fr(book["W5"]["d"]))
        assert pricing.replicate(D3, d) is None
        with pytest.raises(pricing.NotAttainableError):
            pricing.price_by_replication(D3, s3, d)


# =========================================================== W6 / W7 – state-price and null-space facts
class TestW6W7Structure:
    def test_psi_from_arbitrageable_quotes_has_a_negative_component(self, eco, book):
        w = book["W6"]
        quotes = fvec(*fr(w["quotes"]))
        psi = pricing.state_prices(eco["D"], quotes)                        # returned even though not >> 0
        assert tuple(psi) == tuple(fr(w["psi"]))
        assert vecmat(psi, eco["D"]) == quotes and psi[2] < 0

    def test_unhedgeable_direction_of_the_three_asset_market(self, eco, book):
        D3 = [row[:3] for row in eco["D"]]
        basis = pricing.left_null_space(D3)
        assert len(basis) == 1
        n = tuple(Fraction(x) for x in basis[0])
        assert vecmat(n, D3) == (0, 0, 0)
        want = tuple(fr(book["W7"]["unhedgeable_direction"]))                # (0, 1, -2, 1)
        assert all(n[i] * want[j] == n[j] * want[i] for i in range(4) for j in range(4))   # parallel
        assert any(x != 0 for x in n)

    def test_complete_market_has_no_unhedgeable_direction(self, eco):
        assert len(pricing.left_null_space(eco["D"])) == 0

    def test_attainable_payoff_is_orthogonal_to_the_null_direction(self, eco, book):
        D3 = [row[:3] for row in eco["D"]]
        e1, e4 = unit(0, 4), unit(3, 4)                                      # Boom is attainable, Crisis is not
        assert pricing.replicate(D3, e1) is not None
        assert pricing.replicate(D3, e4) is None
        theta = pricing.replicate(D3, e1)
        assert dot(eco["s"][:3], theta) == Fraction(book["W7"]["attainable_example_price"]) == eco["psi"][0]


# =========================================================== Book Problem 5.4 (cheat sheet)
class TestBookProblem54:
    @pytest.mark.parametrize("i", [0, 1, 2])
    def test_permuted_prices(self, book, i):
        b = book["book_problem_5_4"]
        D, case = fr(b["D"]), b["cases"][i]
        s = fvec(*fr(case["s"]))
        psi = pricing.state_prices(D, s)
        if case["psi_solves_all_columns"]:
            assert tuple(psi) == tuple(fr(case["psi_from_first_two"]))      # (1, 0): solves all columns...
            assert not all(x > 0 for x in psi)                              # ...but not strictly positive
        else:
            assert psi is None                                              # third column inconsistent


# =========================================================== input validation
class TestValidation:
    D = [[1, 2], [3, 4]]

    @pytest.mark.parametrize("call", [
        lambda p: p.payoff(TestValidation.D, (1, 2, 3)),
        lambda p: p.payoff(TestValidation.D, (1,)),
        lambda p: p.cost((1, 2, 3), (1, 2)),
        lambda p: p.replicate(TestValidation.D, (1, 2, 3)),
        lambda p: p.state_prices(TestValidation.D, (1, 2, 3)),
        lambda p: p.price_by_state_prices((1, 2), (1, 2, 3)),
        lambda p: p.price_by_risk_neutral((1, 2), 0, (1, 2, 3)),
        lambda p: p.sdf((1, 2), (1, 2, 3)),
        lambda p: p.payoff([[1, 2], [3]], (1, 2)),
        lambda p: p.payoff([], ()),
        lambda p: p.payoff(TestValidation.D, (1, float("nan"))),
        lambda p: p.state_prices(TestValidation.D, (float("inf"), 1)),
        lambda p: p.replicate(TestValidation.D, ("a", 1)),
    ])
    def test_shape_mismatch_and_bad_numbers_are_rejected(self, call):
        with pytest.raises((ValueError, TypeError)):
            call(pricing)

    def test_results_are_exact_fractions_never_floats(self, eco):
        theta = pricing.replicate(eco["D"], unit(3, 4))
        assert all(type(x) is Fraction for x in theta)
        assert type(pricing.price_by_state_prices(eco["psi"], unit(3, 4))) is Fraction


# =========================================================== property tests
# Each docstring says WHY the property is valid under the book's definitions.

@pytest.mark.property
@given(D=wide_2x3(), a=any_fraction(), b=any_fraction(),
       t1=vector(any_fraction(), 3), t2=vector(any_fraction(), 3))
def test_payoff_and_cost_are_linear_in_the_portfolio(D, a, b, t1, t2):
    """c = D theta (5.10) and cost = <s|theta> are linear maps, so linearity holds for ANY D and s."""
    s = (Fraction(1), Fraction(2), Fraction(3))
    mix = tuple(a * x + b * y for x, y in zip(t1, t2))
    p1, p2, pm = (tuple(pricing.payoff(D, t)) for t in (t1, t2, mix))
    assert pm == tuple(a * x + b * y for x, y in zip(p1, p2))
    assert pricing.cost(s, mix) == a * pricing.cost(s, t1) + b * pricing.cost(s, t2)


@pytest.mark.property
@given(D=invertible_matrix(3), theta0=vector(small_int, 3))
def test_replication_reproduces_the_payoff_complete_market(D, theta0):
    """Complete market (rank = Ω): EVERY payoff is attainable (section 5.5), so replicate never returns None."""
    d = matvec(D, theta0)
    theta = pricing.replicate(D, d)
    assert theta is not None and matvec(D, theta) == d
    assert tuple(theta) == tuple(Fraction(x) for x in theta0)               # square invertible => unique


@pytest.mark.property
@given(D=wide_2x3(), theta0=vector(small_int, 3))
def test_replication_reproduces_attainable_payoffs_with_redundant_securities(D, theta0):
    """d = D theta0 is attainable by construction, whatever the shape of D (N > Ω: many solutions)."""
    d = matvec(D, theta0)
    theta = pricing.replicate(D, d)
    assert theta is not None and matvec(D, theta) == d


@pytest.mark.property
@given(D=rank_deficient_3x2(), theta0=vector(small_int, 2), bump=st.integers(1, 5))
def test_replicate_refuses_unattainable_payoffs_instead_of_approximating(D, theta0, bump):
    """Incomplete market: rows satisfy row3 = row1 + row2, so n = (1,1,-1) has n D = 0 and a payoff is
    attainable iff d1 + d2 - d3 = 0. Breaking that must give None, not a least-squares 'closest' portfolio.
    (Replication is only promised for attainable payoffs - the naive 'replication always reproduces d'
    property is FALSE outside complete markets.)"""
    d = list(matvec(D, theta0))
    assert pricing.replicate(D, tuple(d)) is not None                        # attainable control
    d[2] += bump                                                             # now d1 + d2 - d3 = -bump != 0
    assert pricing.replicate(D, tuple(d)) is None


@pytest.mark.property
@given(D=invertible_matrix(3), psi=positive_state_prices(3))
def test_state_prices_recovers_generating_psi(D, psi):
    """Complete market: psi is unique (section 5.5), so psi -> s = psi D -> state_prices must return psi."""
    s = price_row(D, psi)
    assert tuple(pricing.state_prices(D, s)) == tuple(psi)


@pytest.mark.property
@given(D=invertible_matrix(3), s=vector(any_fraction(), 3))
def test_state_prices_always_satisfies_psi_D_equals_s(D, s):
    """Square invertible D: psi = s D^-1 solves psi D = s for ANY s. Positivity is NOT implied (that is the
    arbitrage question), so we assert the equation only."""
    psi = pricing.state_prices(D, s)
    assert psi is not None and vecmat(psi, D) == tuple(Fraction(x) for x in s)


@pytest.mark.property
@given(D=invertible_matrix(3), psi=positive_state_prices(3), c=st.integers(1, 7), k=st.integers(1, 5))
def test_state_prices_scale_linearly_with_prices(D, psi, c, k):
    """psi = s D^-1 is linear in s: scaling every price by c/k scales psi by c/k."""
    s = price_row(D, psi)
    f = Fraction(c, k)
    scaled = pricing.state_prices(D, tuple(f * x for x in s))
    assert tuple(scaled) == tuple(f * x for x in pricing.state_prices(D, s))


@pytest.mark.property
@given(D=wide_2x3(), psi=positive_state_prices(2), d=vector(small_int, 2))
def test_replicating_price_is_independent_of_the_basis(D, psi, d):
    """Quick calculation 5.12. For s = psi D, any two replicating portfolios theta, theta' of d differ by a
    null vector z (D z = 0) and s.z = psi (D z) = 0. Only requires s in the row space of D; arbitrage-freeness
    (psi >> 0) is used just to generate realistic prices."""
    s = price_row(D, psi)
    prices = set()
    for cols in [(0, 1), (0, 2), (1, 2)]:
        minor = D[0][cols[0]] * D[1][cols[1]] - D[0][cols[1]] * D[1][cols[0]]
        if minor == 0:
            continue
        theta = pricing.replicate(D, tuple(Fraction(x) for x in d), columns=cols)
        prices.add(dot(s, theta))
    assume(prices)
    assert prices == {dot(psi, d)}


@pytest.mark.property
@given(D=rank_deficient_3x2(), psi=positive_state_prices(3), theta0=vector(small_int, 2))
def test_replication_cost_equals_psi_dot_d_for_attainable_payoffs(D, psi, theta0):
    """s . theta = psi D theta = psi . d. Needs d = D theta (attainable) but works in incomplete markets too."""
    s = price_row(D, psi)
    d = matvec(D, theta0)
    assert pricing.price_by_replication(D, s, d) == dot(psi, d) == pricing.price_by_state_prices(psi, d)


@pytest.mark.property
@given(D=invertible_matrix(3), psi=positive_state_prices(3), d1=vector(small_int, 3),
       d2=vector(small_int, 3), k=any_fraction())
def test_complete_market_pricing_is_linear_in_the_payoff(D, psi, d1, d2, k):
    """Unique psi => price(d) = psi . d is linear: price(d1 + k d2) = price(d1) + k price(d2).
    False in incomplete markets for the bounds (they are sub/super-additive), true here."""
    s = price_row(D, psi)
    mix = tuple(x + k * y for x, y in zip(d1, d2))
    P = lambda d: pricing.price_by_replication(D, s, tuple(Fraction(x) for x in d))   # noqa: E731
    assert P(mix) == P(d1) + k * P(d2)


@pytest.mark.property
@given(psi=positive_state_prices(4), d=vector(any_fraction(), 4))
def test_risk_neutral_identities(psi, d):
    """(5.54)-(5.57): q = psi/Σψ sums to 1 and is strictly positive iff psi >> 0; 1/(1+r) = Σψ;
    E_Q[d]/(1+r) = psi . d. All are algebraic identities given psi >> 0."""
    q = pricing.risk_neutral_probabilities(psi)
    r = pricing.risk_free_rate(psi)
    assert sum(q) == 1 and all(x > 0 for x in q)
    assert 1 / (1 + r) == sum(psi)
    assert pricing.price_by_risk_neutral(q, r, tuple(d)) == dot(psi, d)


@pytest.mark.property
@given(D=invertible_matrix(3), s=vector(any_fraction(), 3), d=vector(small_int, 3))
def test_equivalent_exact_inputs_give_identical_outputs_and_calls_are_deterministic(D, s, d):
    """int / Fraction / 'a/b' strings are the same rational number, and the functions are pure."""
    as_frac = ([[Fraction(x) for x in r] for r in D], tuple(Fraction(x) for x in s))
    as_str = ([[str(Fraction(x)) for x in r] for r in D], tuple(str(Fraction(x)) for x in s))
    a, b = pricing.state_prices(*as_frac), pricing.state_prices(*as_str)
    assert tuple(a) == tuple(b) == tuple(pricing.state_prices(D, s)) == tuple(pricing.state_prices(*as_frac))
    assert tuple(pricing.replicate(D, d)) == tuple(pricing.replicate(as_str[0], d))
