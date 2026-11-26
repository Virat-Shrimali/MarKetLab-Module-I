"""Agent-written tests for economy.py behaviour that tests/unit/test_economy.py does not pin down.

Each test covers an implementation choice reported to the owner (bool rejection, duplicate names,
unknown config keys, direct-construction validation, exact config serialisation). The W3 economy is
written out here instead of read from tests/fixtures so these tests stay independent of tests/.
"""

from __future__ import annotations

import json
from fractions import Fraction

import numpy as np
import pytest

import marketlab_core.economy as economy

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


def cfg(**changes: object) -> dict[str, object]:
    out = json.loads(json.dumps(W3))
    out.update(changes)
    return out


@pytest.mark.parametrize("bad", [True, False])
def test_booleans_are_not_numbers(bad: bool) -> None:
    with pytest.raises(TypeError):
        economy.to_fraction(bad)


def test_whitespace_and_exponent_strings_are_exact() -> None:
    assert economy.to_fraction(" 2/3 ") == Fraction(2, 3)
    assert economy.to_fraction("1e-3") == Fraction(1, 1000)
    assert economy.to_fraction(1e-05) == Fraction(1, 100000)


def test_numpy_scalars() -> None:
    """NumPy 2 reprs float64 as 'np.float64(0.988)'; LP output arrives as float64 (owner review)."""
    assert economy.to_fraction(np.float64(0.988)) == Fraction(247, 250)
    assert economy.to_fraction(np.int64(3)) == Fraction(3)
    with pytest.raises(ValueError):
        economy.to_fraction(np.float64("nan"))
    with pytest.raises(TypeError):  # float32 digits describe a 24-bit value; not read as exact
        economy.to_fraction(np.float32(0.988))


@pytest.mark.parametrize("key", ["states", "assets"])
def test_duplicate_names_are_rejected(key: str) -> None:
    names = list(W3[key])  # type: ignore[call-overload]
    names[1] = names[0]
    with pytest.raises(economy.EconomyConfigError):
        economy.load_economy(cfg(**{key: names}))


def test_blank_name_is_rejected() -> None:
    with pytest.raises(economy.EconomyConfigError):
        economy.load_economy(cfg(states=["Boom", " ", "Recession", "Crisis"]))


def test_misspelt_key_is_rejected_not_ignored() -> None:
    bad = cfg()
    bad["sp"] = ["0.96", "0.988", "0.992", "0.98"]
    with pytest.raises(economy.EconomyConfigError, match="unknown"):
        economy.load_economy(bad)


def test_quoted_price_row_of_wrong_length_is_rejected() -> None:
    with pytest.raises(economy.EconomyConfigError):
        economy.load_economy(cfg(s=["24/25", "247/250", "124/125"]))


def test_non_mapping_config_is_rejected() -> None:
    with pytest.raises(economy.EconomyConfigError):
        economy.load_economy([("states", W3["states"])])  # type: ignore[arg-type]


def test_direct_construction_is_validated_too() -> None:
    e = economy.load_economy(cfg())
    with pytest.raises(economy.EconomyConfigError):
        economy.Economy(
            states=e.states, assets=e.assets, D=e.D, p=e.p, psi=(Fraction(0),) + e.psi[1:]
        )
    with pytest.raises(economy.EconomyConfigError):  # floats must not slip in around load_economy
        economy.Economy(states=e.states, assets=e.assets, D=e.D, p=e.p, psi=(0.2,) + e.psi[1:])  # type: ignore[arg-type]


def test_config_is_json_safe_exact_strings_and_includes_consistent_s() -> None:
    e = economy.load_economy(cfg())
    conf = e.to_config()
    assert json.loads(json.dumps(conf)) == conf
    assert conf["s"] == ["24/25", "247/250", "124/125", "49/50"]
    assert conf["psi"] == ["1/5", "19/50", "6/25", "7/50"]


def test_variants_keep_asset_order_and_name_arrow_securities() -> None:
    e = economy.load_economy(cfg())
    sub = e.with_assets(["B", "Bond"])
    assert sub.assets == ("B", "Bond")
    assert sub.prices() == (Fraction(124, 125), Fraction(24, 25))
    arrow = e.arrow_securities()
    assert arrow.assets == ("Arrow Boom", "Arrow Normal", "Arrow Recession", "Arrow Crisis")
    assert economy.load_economy(arrow.to_config()) == arrow


def test_incomplete_variant_round_trips_through_config() -> None:
    sub = economy.load_economy(cfg()).with_assets(["Bond", "A", "B"])
    assert economy.load_economy(sub.to_config()) == sub
