"""Agent-written tests for pricing.py behaviour that tests/unit/test_pricing.py does not pin down.

Covers: refusing an ambiguous replication cost (InconsistentPricesError), validation of the
``columns`` argument, the probability checks in price_by_risk_neutral / sdf, and NumPy inputs.
Matrices are written out here so these tests stay independent of tests/.
"""

from __future__ import annotations

from fractions import Fraction

import numpy as np
import pytest

import marketlab_core.pricing as pricing

F = Fraction
# W1 (book Example 5.1): column 3 = 2 x column 1; consistent prices are s3 = 2 s1.
W1_D = [[1, 3, 2], [2, 0, 4]]
W3_D = [
    ["1", "1.8", "0.9", "3.0"],
    ["1", "1.1", "1.0", "1.0"],
    ["1", "0.7", "1.1", "0.0"],
    ["1", "0.3", "1.2", "0.0"],
]


def test_ambiguous_replication_cost_is_refused() -> None:
    # d = (2, 4) is replicated by (2, 0, 0) at cost 2 or by (0, 0, 1) at cost 3 when s3 = 3 != 2 s1.
    with pytest.raises(pricing.InconsistentPricesError):
        pricing.price_by_replication(W1_D, (1, 2, 3), (2, 4))
    assert (
        pricing.price_by_replication(W1_D, (1, 2, 2), (2, 4)) == 2
    )  # consistent prices: unique cost


def test_price_security_refuses_prices_with_no_state_price_vector() -> None:
    with pytest.raises(pricing.InconsistentPricesError):
        pricing.price_security(W1_D, (1, 2, 3), (1, 1))


def test_error_types_are_value_errors() -> None:
    for exc in (
        pricing.IncompleteMarketError,
        pricing.NotAttainableError,
        pricing.InconsistentPricesError,
    ):
        assert issubclass(exc, ValueError)


@pytest.mark.parametrize("columns", [(), (0, 0), (3,), (-1, 1), (True, 1), "01", (0.0, 1)])
def test_invalid_columns_are_rejected(columns: object) -> None:
    with pytest.raises(ValueError):
        pricing.replicate(W1_D, (3, 2), columns=columns)  # type: ignore[arg-type]


def test_independent_columns_that_do_not_span_d_give_none() -> None:
    # Column 1 alone spans (1, 2); d = (3, 0) is attainable overall but not with that column.
    assert pricing.replicate(W1_D, (3, 0), columns=(0,)) is None
    assert pricing.replicate(W1_D, (3, 0)) is not None


def test_replicate_with_columns_puts_zeros_elsewhere() -> None:
    assert pricing.replicate(W1_D, (2, 4), columns=(2,)) == (F(0), F(0), F(1))


def test_risk_neutral_price_requires_a_probability_vector_and_positive_gross_rate() -> None:
    with pytest.raises(ValueError):
        pricing.price_by_risk_neutral((F(1, 2), F(1, 3)), 0, (1, 1))  # sums to 5/6
    with pytest.raises(ValueError):
        pricing.price_by_risk_neutral((F(1), F(0)), 0, (1, 1))  # not strictly positive
    with pytest.raises(ValueError):
        pricing.price_by_risk_neutral((F(1, 2), F(1, 2)), -1, (1, 1))  # 1 + r = 0


def test_sdf_requires_probabilities_summing_to_one_but_allows_negative_psi() -> None:
    with pytest.raises(ValueError):
        pricing.sdf((F(1, 2), F(1, 2)), (F(1, 2), F(1, 3)))
    assert pricing.sdf((F(-1, 5), F(1)), (F(1, 2), F(1, 2))) == (F(-2, 5), F(2))


def test_numpy_float_inputs_are_read_exactly() -> None:
    D = np.array([[float(x) for x in row] for row in W3_D])
    theta = pricing.replicate(D.tolist(), (0, 0, 0, 1))
    assert theta == (F(6), F(-10, 3), F(-10, 3), F(1))  # W4
    # Lists of np.float64 scalars (e.g. iterating LP output) are read exactly too.
    assert pricing.replicate([list(r) for r in D], list(np.array([0.0, 0.0, 0.0, 1.0]))) == theta


def test_numpy_arrays_must_be_converted_explicitly() -> None:
    """Arrays are rejected loudly rather than guessed at; callers pass ``array.tolist()``."""
    with pytest.raises(TypeError):
        pricing.replicate(W1_D, np.array([3.0, 2.0]))


def test_left_null_space_of_a_rank_deficient_square_matrix() -> None:
    basis = pricing.left_null_space([[1, 2], [2, 4]])
    assert len(basis) == 1
    n = basis[0]
    assert n[0] * 1 + n[1] * 2 == 0 and n[0] * 2 + n[1] * 4 == 0 and any(n)
