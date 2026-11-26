"""marketlab_core.economy: exact parsing, config validation, the W3 economy.

Contract under test (see tests/README.md):
    to_fraction(x) -> Fraction        accepts int, str, Fraction, float (floats via shortest repr)
    to_vector(xs), to_matrix(rows)    rectangular, non-empty, finite, returns Fractions
    load_economy(config) -> Economy   raises EconomyConfigError (a ValueError) on invalid config
    Economy: states, assets, D, p, psi, n_states, n_assets, prices(), to_config(),
             with_assets(names), arrow_securities()
"""
from __future__ import annotations

import copy
import math
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

import marketlab_core.economy as economy

pytestmark = pytest.mark.unit


# ------------------------------------------------------------------ exact parsing (W3 edge case)
class TestToFraction:
    def test_decimal_string_is_exact(self):
        assert economy.to_fraction("0.988") == Fraction(247, 250)

    def test_float_is_read_as_its_decimal_text_not_its_binary_value(self):
        # W3: "Load decimals via Fraction('0.988'), never Fraction(0.988)".
        assert economy.to_fraction(0.988) == Fraction(247, 250)
        assert economy.to_fraction(0.988) != Fraction(0.988)          # the trap
        assert economy.to_fraction(0.1) == Fraction(1, 10)

    @pytest.mark.parametrize("x, want", [(3, Fraction(3)), ("2/3", Fraction(2, 3)),
                                         (Fraction(7, 50), Fraction(7, 50)), ("-1.5", Fraction(-3, 2))])
    def test_other_exact_inputs(self, x, want):
        assert economy.to_fraction(x) == want

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), -math.inf, None, "abc", "", "1/0", [1]])
    def test_rejects_non_finite_or_non_numeric(self, bad):
        with pytest.raises((ValueError, TypeError, ZeroDivisionError)):
            economy.to_fraction(bad)

    @given(n=st.integers(-10**6, 10**6), k=st.integers(0, 6))
    @pytest.mark.property
    def test_equivalent_rational_inputs_give_equal_outputs(self, n, k):
        """Valid because |n| < 1e6, k <= 6: the decimal has <= 13 digits, so float repr round-trips."""
        text = f"{n}e-{k}"
        ref = Fraction(text)
        assert economy.to_fraction(text) == ref
        assert economy.to_fraction(float(text)) == ref
        assert economy.to_fraction(ref) == ref
        assert economy.to_fraction(f"{ref.numerator}/{ref.denominator}") == ref


class TestToMatrixVector:
    def test_matrix_roundtrip_returns_fractions(self):
        M = economy.to_matrix([[1, "1.8"], [1, 0.7]])
        assert [[type(x) for x in r] for r in M] == [[Fraction, Fraction]] * 2
        assert M[0][1] == Fraction(9, 5) and M[1][1] == Fraction(7, 10)

    @pytest.mark.parametrize("bad", [[], [[]], [[1, 2], [3]], [[1, float("nan")]], [[1, "x"]], "12", [1, 2]])
    def test_matrix_rejects_empty_ragged_nonfinite(self, bad):
        with pytest.raises((ValueError, TypeError)):
            economy.to_matrix(bad)

    @pytest.mark.parametrize("bad", [[], [1, float("inf")], [[1], [2]], ["a"]])
    def test_vector_rejects_empty_nonfinite_nested(self, bad):
        with pytest.raises((ValueError, TypeError)):
            economy.to_vector(bad)


# ------------------------------------------------------------------ the W3 economy
class TestLoadEconomy:
    def test_matches_workbook_w3(self, eco_config, eco):
        e = economy.load_economy(eco_config)
        assert e.n_states == 4 and e.n_assets == 4
        assert tuple(e.psi) == eco["psi"] and tuple(e.p) == eco["p"]
        assert tuple(map(tuple, e.D)) == tuple(map(tuple, eco["D"]))
        assert tuple(e.prices()) == eco["s"]                       # s = psi D, exactly
        assert tuple(e.states) == eco["states"] and tuple(e.assets) == eco["assets"]

    def test_float_style_and_fraction_style_configs_give_equal_economies(self, eco_config, eco):
        exact = copy.deepcopy(eco_config)
        exact["psi"] = [str(x) for x in eco["psi"]]
        exact["p"] = [str(x) for x in eco["p"]]
        exact["D"] = [[str(x) for x in row] for row in eco["D"]]
        float_style = copy.deepcopy(eco_config)
        float_style["psi"] = [float(x) for x in eco["psi"]]
        float_style["D"] = [[float(x) for x in row] for row in eco["D"]]
        assert economy.load_economy(exact) == economy.load_economy(float_style)

    def test_config_roundtrip(self, eco_config):
        e = economy.load_economy(eco_config)
        assert economy.load_economy(e.to_config()) == e

    def test_quoted_price_row_is_checked_against_psi_D(self, eco_config, eco):
        ok = {**eco_config, "s": [str(x) for x in eco["s"]]}
        assert economy.load_economy(ok).prices() is not None
        bad_s = list(ok["s"])
        bad_s[1] = "0.95"
        with pytest.raises(economy.EconomyConfigError):
            economy.load_economy({**eco_config, "s": bad_s})

    @pytest.mark.parametrize("mutate, why", [
        (lambda c: c["psi"].__setitem__(2, "0"), "psi must be strictly positive (zero)"),
        (lambda c: c["psi"].__setitem__(2, "-0.24"), "psi must be strictly positive (negative)"),
        (lambda c: c["p"].__setitem__(0, "0.29"), "p must sum to 1"),
        (lambda c: (c["p"].__setitem__(3, "0"), c["p"].__setitem__(0, "0.37")), "p must be >> 0 (M undefined at p = 0)"),
        (lambda c: c["p"].__setitem__(1, "-0.45"), "p negative"),
        (lambda c: c["psi"].pop(), "len(psi) != number of states"),
        (lambda c: c["p"].pop(), "len(p) != number of states"),
        (lambda c: c["D"].pop(), "D rows != number of states"),
        (lambda c: [r.pop() for r in c["D"]], "D columns != number of assets"),
        (lambda c: c["D"][1].pop(), "ragged D"),
        (lambda c: c.pop("psi"), "missing psi"),
    ])
    def test_invalid_config_is_rejected_not_silently_accepted(self, eco_config, mutate, why):
        cfg = copy.deepcopy(eco_config)
        mutate(cfg)
        with pytest.raises(economy.EconomyConfigError):
            economy.load_economy(cfg)

    def test_error_type_is_a_valueerror(self):
        assert issubclass(economy.EconomyConfigError, ValueError)


class TestMarketVariants:
    def test_incomplete_market_rounds_9_to_12_drop_stock_c(self, eco_config, eco):
        e = economy.load_economy(eco_config).with_assets(["Bond", "A", "B"])
        assert e.n_states == 4 and e.n_assets == 3
        assert tuple(e.assets) == ("Bond", "A", "B")
        assert tuple(e.prices()) == eco["s"][:3]
        assert tuple(e.psi) == eco["psi"]                          # underlying psi is unchanged
        assert [tuple(r) for r in e.D] == [tuple(r[:3]) for r in eco["D"]]

    def test_with_assets_rejects_unknown_or_duplicate_names(self, eco_config):
        e = economy.load_economy(eco_config)
        for bad in (["Bond", "Z"], ["Bond", "Bond"], []):
            with pytest.raises(ValueError):
                e.with_assets(bad)

    def test_arrow_securities_for_rounds_1_to_4(self, eco_config, eco):
        a = economy.load_economy(eco_config).arrow_securities()
        n = 4
        assert [tuple(r) for r in a.D] == [tuple(Fraction(int(i == j)) for j in range(n)) for i in range(n)]
        assert tuple(a.prices()) == eco["psi"]                     # Arrow security n costs psi_n
        assert a.n_assets == 4
