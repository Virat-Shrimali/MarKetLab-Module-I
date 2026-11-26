"""The Module 1 economy: exact parsing, configuration validation and market variants.

Conventions (AGENTS.md section 4, build document section 3):

* ``D`` has shape ``Omega x N``: row ``omega`` is a state, column ``n`` is an asset.
* ``psi`` (state prices) and ``p`` (true probabilities) are row vectors of length ``Omega``.
* The no-arbitrage price row is ``s = psi D``, i.e. ``s_n = sum_omega psi_omega * D[omega][n]``.

Every number is held as an exact ``fractions.Fraction``. Floats are accepted only as input and are read
through their shortest decimal text (``0.988 -> 247/250``), never through their binary value
(``Fraction(0.988)`` is a 53-bit approximation and is never constructed here).

The economy is defined by its state prices ``psi``; quoted prices ``s`` are derived from it. A config may
also carry ``s``, in which case it must equal ``psi D`` exactly.
"""

from __future__ import annotations

import math
import numbers
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

__all__ = [
    "Economy",
    "EconomyConfigError",
    "load_economy",
    "to_fraction",
    "to_matrix",
    "to_vector",
]

Vector = tuple[Fraction, ...]
Matrix = tuple[Vector, ...]

REQUIRED_KEYS: tuple[str, ...] = ("states", "assets", "p", "psi", "D")
OPTIONAL_KEYS: tuple[str, ...] = ("s",)


class EconomyConfigError(ValueError):
    """An economy configuration is malformed or violates a model assumption."""


# --------------------------------------------------------------------------------------- exact parsing
def to_fraction(x: object) -> Fraction:
    """Convert one scalar to an exact ``Fraction``.

    Accepted inputs:

    * ``Fraction`` / ``int`` (any ``numbers.Rational`` except ``bool``): converted exactly.
    * ``str``: parsed by ``Fraction`` (``"0.988"``, ``"2/3"``, ``"-1.5"``, ``"1e-3"``).
    * ``float`` (including subclasses such as ``numpy.float64``, which LP solvers return): converted to
      a plain ``float`` and read through ``repr``, Python's shortest decimal text that round-trips to
      the same float, so ``0.988 -> 247/250`` and ``0.1 -> 1/10``. (NumPy 2 prints
      ``np.float64(0.988)`` for its own repr, hence the conversion.) ``numpy.float32`` is not a
      ``float`` subclass and is rejected: its shortest digits describe a 24-bit value.

    Numerical limitation: a float that is the result of float arithmetic is read as the decimal it
    prints as (``0.1 + 0.2 -> 30000000000000004/10**17``, not ``3/10``). Pass strings or Fractions
    when the intended value is not a short decimal literal.

    Raises:
        TypeError: for ``bool``, ``None``, containers and other non-numeric types.
        ValueError: for NaN, infinities, empty or non-numeric strings.
        ZeroDivisionError: for a string with a zero denominator such as ``"1/0"``.
    """
    if isinstance(x, bool):
        raise TypeError("a boolean is not a number here; pass an int, str, Fraction or float")
    if isinstance(x, Fraction):
        return x
    if isinstance(x, numbers.Rational):
        return Fraction(int(x.numerator), int(x.denominator))
    if isinstance(x, float):
        if not math.isfinite(x):
            raise ValueError(f"{x!r} is not a finite number")
        return Fraction(repr(float(x)))
    if isinstance(x, str):
        text = x.strip()
        if not text:
            raise ValueError("empty string is not a number")
        try:
            return Fraction(text)
        except ValueError:
            raise ValueError(f"{x!r} is not a finite number") from None
    raise TypeError(f"cannot read {type(x).__name__} {x!r} as an exact number")


def _require_sequence(xs: object, what: str) -> Sequence[object]:
    """Return ``xs`` as a sequence, rejecting strings/bytes (which are sequences of characters)."""
    if isinstance(xs, (str, bytes)) or not isinstance(xs, Sequence):
        raise TypeError(f"{what} must be a list or tuple, got {type(xs).__name__}")
    return xs


def to_vector(xs: object) -> Vector:
    """Convert a non-empty flat sequence of scalars to a tuple of exact Fractions.

    Each element goes through :func:`to_fraction`; nested sequences are rejected (TypeError).

    Raises:
        TypeError: if ``xs`` is not a list/tuple or an element is not a scalar.
        ValueError: if ``xs`` is empty or an element is not finite.
    """
    seq = _require_sequence(xs, "vector")
    if len(seq) == 0:
        raise ValueError("vector must not be empty")
    return tuple(to_fraction(v) for v in seq)


def to_matrix(rows: object) -> Matrix:
    """Convert a non-empty rectangular sequence of rows to a tuple of tuples of exact Fractions.

    Shape is preserved as given: ``rows[i][j]`` becomes ``M[i][j]``; nothing is transposed.

    Raises:
        TypeError: if ``rows`` or a row is not a list/tuple, or an entry is not a scalar.
        ValueError: if the matrix or a row is empty, rows have different lengths, or an entry is not finite.
    """
    seq = _require_sequence(rows, "matrix")
    if len(seq) == 0:
        raise ValueError("matrix must have at least one row")
    matrix = tuple(
        to_vector(_require_sequence(row, f"matrix row {i}")) for i, row in enumerate(seq)
    )
    width = len(matrix[0])
    for i, row in enumerate(matrix):
        if len(row) != width:
            raise ValueError(f"matrix is ragged: row 0 has {width} entries, row {i} has {len(row)}")
    return matrix


# --------------------------------------------------------------------------------------- the economy
def _names(xs: object, what: str) -> tuple[str, ...]:
    """Validate a non-empty list of distinct, non-blank names."""
    seq = _require_sequence(xs, what)
    if len(seq) == 0:
        raise ValueError(f"{what} must not be empty")
    names: list[str] = []
    for x in seq:
        if not isinstance(x, str) or not x.strip():
            raise ValueError(f"every entry of {what} must be a non-blank string, got {x!r}")
        names.append(x)
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise ValueError(f"{what} contains duplicates: {duplicates}")
    return tuple(names)


def _price_row(psi: Vector, D: Matrix) -> Vector:
    """``s = psi D`` (row vector times Omega x N matrix -> row vector of length N), exactly."""
    n_assets = len(D[0])
    return tuple(
        sum((psi[w] * D[w][n] for w in range(len(D))), Fraction(0)) for n in range(n_assets)
    )


def _fmt(x: Fraction) -> str:
    """Exact fraction string used on the wire and in configs (``"24/25"``, ``"3"``)."""
    return str(x)


@dataclass(frozen=True)
class Economy:
    """A one-period economy with ``Omega`` states and ``N`` traded assets.

    Attributes:
        states: state names, length ``Omega``.
        assets: asset names, length ``N``.
        D: payoff matrix, ``Omega x N``; ``D[omega][n]`` is what asset ``n`` pays in state ``omega``.
        p: true state probabilities, length ``Omega``; strictly positive and summing to 1 exactly
            (strict positivity keeps the stochastic discount factor ``psi / p`` defined).
        psi: state prices, length ``Omega``; strictly positive (``psi >> 0``), so the quoted prices
            ``s = psi D`` admit no arbitrage (Theorem 5.1).

    ``psi`` is the economy's primitive even when the traded assets do not span all states
    (``rank D < Omega``, rounds 9-12): there it is one of many state-price vectors consistent with the
    quotes, and it is the one the game draws prices from.

    Construction validates every invariant, so any ``Economy`` instance is a valid economy. Prefer
    :func:`load_economy` for configs with untyped numbers.

    Raises:
        EconomyConfigError: on a type, shape, positivity or normalisation violation.
    """

    states: tuple[str, ...]
    assets: tuple[str, ...]
    D: Matrix
    p: Vector
    psi: Vector

    def __post_init__(self) -> None:
        try:
            states = _names(self.states, "states")
            assets = _names(self.assets, "assets")
        except (TypeError, ValueError) as exc:
            raise EconomyConfigError(str(exc)) from None
        if states != self.states or assets != self.assets:
            raise EconomyConfigError("states and assets must be tuples of strings")
        for name, value in (("p", self.p), ("psi", self.psi)):
            if not isinstance(value, tuple) or not all(type(x) is Fraction for x in value):
                raise EconomyConfigError(
                    f"{name} must be a tuple of Fractions; use load_economy for raw input"
                )
        if not isinstance(self.D, tuple) or not all(
            isinstance(row, tuple) and all(type(x) is Fraction for x in row) for row in self.D
        ):
            raise EconomyConfigError(
                "D must be a tuple of tuples of Fractions; use load_economy for raw input"
            )

        n_states, n_assets = len(self.states), len(self.assets)
        if len(self.psi) != n_states:
            raise EconomyConfigError(
                f"psi has {len(self.psi)} entries but there are {n_states} states"
            )
        if len(self.p) != n_states:
            raise EconomyConfigError(f"p has {len(self.p)} entries but there are {n_states} states")
        if len(self.D) != n_states:
            raise EconomyConfigError(
                f"D has {len(self.D)} rows but there are {n_states} states (rows are states)"
            )
        for w, row in enumerate(self.D):
            if len(row) != n_assets:
                raise EconomyConfigError(
                    f"D row {w} ({self.states[w]}) has {len(row)} entries but there are {n_assets} assets"
                )

        for w, x in enumerate(self.psi):
            if x <= 0:
                raise EconomyConfigError(
                    f"state price for {self.states[w]} is {x}; state prices must be strictly positive"
                )
        for w, x in enumerate(self.p):
            if x <= 0:
                raise EconomyConfigError(
                    f"probability of {self.states[w]} is {x}; probabilities must be strictly positive"
                )
        total = sum(self.p, Fraction(0))
        if total != 1:
            raise EconomyConfigError(f"probabilities sum to {total}, not exactly 1")

    @property
    def n_states(self) -> int:
        """Number of states ``Omega`` (rows of ``D``)."""
        return len(self.states)

    @property
    def n_assets(self) -> int:
        """Number of traded assets ``N`` (columns of ``D``)."""
        return len(self.assets)

    def prices(self) -> Vector:
        """Equilibrium-consistent price row ``s = psi D`` (length ``N``), computed exactly."""
        return _price_row(self.psi, self.D)

    def to_config(self) -> dict[str, object]:
        """Serialise to a JSON-safe config with exact fraction strings.

        Includes the derived price row ``s`` for readability; :func:`load_economy` re-checks it, so
        ``load_economy(e.to_config()) == e``.
        """
        return {
            "states": list(self.states),
            "assets": list(self.assets),
            "p": [_fmt(x) for x in self.p],
            "psi": [_fmt(x) for x in self.psi],
            "D": [[_fmt(x) for x in row] for row in self.D],
            "s": [_fmt(x) for x in self.prices()],
        }

    def with_assets(self, names: Sequence[str]) -> Economy:
        """The same economy with only the named assets traded, in the given order.

        ``D`` keeps the selected columns; ``psi`` and ``p`` are unchanged (rounds 9-12 delist stock C,
        leaving an incomplete market whose prices are still ``psi D``).

        Raises:
            ValueError: if ``names`` is empty, has duplicates, or names an unknown asset.
        """
        selected = _names(names, "asset selection")
        unknown = [n for n in selected if n not in self.assets]
        if unknown:
            raise ValueError(f"unknown assets {unknown}; available: {list(self.assets)}")
        columns = [self.assets.index(n) for n in selected]
        D = tuple(tuple(row[c] for c in columns) for row in self.D)
        return Economy(states=self.states, assets=selected, D=D, p=self.p, psi=self.psi)

    def arrow_securities(self) -> Economy:
        """The complete market of Arrow securities (rounds 1-4).

        ``D`` is the ``Omega x Omega`` identity: security ``omega`` pays 1 in state ``omega`` and 0
        elsewhere, so its price is ``psi_omega``. Securities are named ``"Arrow <state>"``.
        """
        n = self.n_states
        D = tuple(tuple(Fraction(int(i == j)) for j in range(n)) for i in range(n))
        assets = tuple(f"Arrow {state}" for state in self.states)
        return Economy(states=self.states, assets=assets, D=D, p=self.p, psi=self.psi)


def load_economy(config: Mapping[str, object]) -> Economy:
    """Build a validated :class:`Economy` from a JSON-style config.

    Required keys: ``states``, ``assets``, ``p``, ``psi``, ``D`` (``Omega x N``, rows are states).
    Optional key: ``s``, a quoted price row that must equal ``psi D`` exactly. Unknown keys are
    rejected so that a misspelt key is not silently ignored. Numbers may be ints, strings, Fractions
    or floats (see :func:`to_fraction`).

    Raises:
        EconomyConfigError: for missing or unknown keys, unparseable numbers, shape mismatches,
            ``psi`` not strictly positive, ``p`` not strictly positive or not summing to 1, or a
            quoted ``s`` that differs from ``psi D``.
    """
    if not isinstance(config, Mapping):
        raise EconomyConfigError(f"economy config must be a mapping, got {type(config).__name__}")
    missing = [k for k in REQUIRED_KEYS if k not in config]
    if missing:
        raise EconomyConfigError(f"economy config is missing {missing}")
    unknown = sorted(str(k) for k in config if k not in REQUIRED_KEYS + OPTIONAL_KEYS)
    if unknown:
        raise EconomyConfigError(f"economy config has unknown keys {unknown}")

    try:
        states = _names(config["states"], "states")
        assets = _names(config["assets"], "assets")
        p = to_vector(config["p"])
        psi = to_vector(config["psi"])
        D = to_matrix(config["D"])
        quoted = to_vector(config["s"]) if "s" in config else None
    except (TypeError, ValueError, ZeroDivisionError) as exc:
        raise EconomyConfigError(f"invalid economy config: {exc}") from None

    economy = Economy(states=states, assets=assets, D=D, p=p, psi=psi)

    if quoted is not None:
        if len(quoted) != economy.n_assets:
            raise EconomyConfigError(
                f"s has {len(quoted)} entries but there are {economy.n_assets} assets"
            )
        implied = economy.prices()
        for n, (given, want) in enumerate(zip(quoted, implied, strict=True)):
            if given != want:
                raise EconomyConfigError(
                    f"quoted price of {economy.assets[n]} is {given} but psi D gives {want}"
                )
    return economy
