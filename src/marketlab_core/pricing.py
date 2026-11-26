"""State prices, replication, completeness and risk-neutral quantities, in exact arithmetic.

Conventions (AGENTS.md section 4):

* ``D`` has shape ``Omega x N``: rows are states, columns are assets.
* ``s`` (prices, length ``N``) and ``psi`` (state prices, length ``Omega``) are row vectors.
* ``theta`` (portfolio, length ``N``) is a column vector.
* Pricing identity ``s = psi D``; portfolio payoff ``D theta`` (length ``Omega``); cost ``s . theta``.

All linear algebra is exact Gauss-Jordan elimination over ``fractions.Fraction``; no floating point,
no solver, no tolerance. Inputs may be ints, Fractions, strings or floats and are parsed with
:func:`marketlab_core.economy.to_fraction` (floats via their shortest decimal text).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

from marketlab_core.economy import to_matrix, to_vector

__all__ = [
    "IncompleteMarketError",
    "InconsistentPricesError",
    "NotAttainableError",
    "PriceResult",
    "cost",
    "is_complete",
    "left_null_space",
    "payoff",
    "price_by_replication",
    "price_by_risk_neutral",
    "price_by_state_prices",
    "price_security",
    "rank",
    "replicate",
    "risk_free_rate",
    "risk_neutral_probabilities",
    "sdf",
    "state_prices",
]

Vector = tuple[Fraction, ...]
Matrix = tuple[Vector, ...]


class IncompleteMarketError(ValueError):
    """``rank D < Omega``: state prices consistent with ``s`` are not unique (or do not exist)."""


class NotAttainableError(ValueError):
    """The payoff is not in the span of the asset payoffs, so it has no replication cost."""


class InconsistentPricesError(ValueError):
    """The prices ``s`` are not of the form ``psi D``, so a replication cost would not be unique."""


# ------------------------------------------------------------------------------ exact linear algebra
def _rref(
    rows: Sequence[Sequence[Fraction]], n_cols: int
) -> tuple[list[list[Fraction]], list[int]]:
    """Reduced row-echelon form by Gauss-Jordan elimination (exact).

    Returns the reduced matrix and the pivot column indices, in increasing order. Pivots are taken as
    the first non-zero entry at or below the current row, so the result is deterministic.
    """
    A = [list(r) for r in rows]
    pivots: list[int] = []
    r = 0
    for c in range(n_cols):
        if r == len(A):
            break
        pivot_row = next((i for i in range(r, len(A)) if A[i][c] != 0), None)
        if pivot_row is None:
            continue
        A[r], A[pivot_row] = A[pivot_row], A[r]
        lead = A[r][c]
        A[r] = [x / lead for x in A[r]]
        for i in range(len(A)):
            if i != r and A[i][c] != 0:
                factor = A[i][c]
                A[i] = [a - factor * b for a, b in zip(A[i], A[r], strict=True)]
        pivots.append(c)
        r += 1
    return A, pivots


def _solve(A: Matrix, b: Vector) -> Vector | None:
    """One exact solution ``x`` of ``A x = b`` (``A`` is ``m x n``), or ``None`` if none exists.

    When the solution is not unique, free variables are set to zero (a basic solution supported on
    the pivot columns, i.e. the first linearly independent columns of ``A``).
    """
    n = len(A[0])
    augmented = [list(row) + [rhs] for row, rhs in zip(A, b, strict=True)]
    R, pivots = _rref(augmented, n + 1)
    if pivots and pivots[-1] == n:  # a row reads 0 = non-zero: inconsistent
        return None
    x = [Fraction(0)] * n
    for i, c in enumerate(pivots):
        x[c] = R[i][n]
    return tuple(x)


def _null_space(A: Matrix) -> tuple[Vector, ...]:
    """Basis of ``{x : A x = 0}`` (one vector per free column of the RREF), exact."""
    n = len(A[0])
    R, pivots = _rref(A, n)
    basis: list[Vector] = []
    for free in (c for c in range(n) if c not in pivots):
        x = [Fraction(0)] * n
        x[free] = Fraction(1)
        for i, c in enumerate(pivots):
            x[c] = -R[i][free]
        basis.append(tuple(x))
    return tuple(basis)


def _transpose(A: Matrix) -> Matrix:
    return tuple(tuple(A[i][j] for i in range(len(A))) for j in range(len(A[0])))


def _matvec(A: Matrix, x: Vector) -> Vector:
    return tuple(sum((a * b for a, b in zip(row, x, strict=True)), Fraction(0)) for row in A)


def _dot(a: Vector, b: Vector) -> Fraction:
    return sum((x * y for x, y in zip(a, b, strict=True)), Fraction(0))


def _vecmat(v: Vector, A: Matrix) -> Vector:
    """Row vector times matrix: ``(v A)_n = sum_i v_i A[i][n]``."""
    return _matvec(_transpose(A), v)


# ------------------------------------------------------------------------------ input validation
def _vector_of_length(x: object, length: int, what: str) -> Vector:
    v = to_vector(x)
    if len(v) != length:
        raise ValueError(f"{what} has {len(v)} entries, expected {length}")
    return v


def _require_strictly_positive(v: Vector, what: str) -> None:
    for i, x in enumerate(v):
        if x <= 0:
            raise ValueError(f"{what}[{i}] = {x}; {what} must be strictly positive")


# ------------------------------------------------------------------------------ payoffs and costs
def payoff(D: object, theta: object) -> Vector:
    """Portfolio payoff ``c = D theta`` (eq. 5.10).

    Args:
        D: payoff matrix, ``Omega x N``.
        theta: portfolio, length ``N``.

    Returns:
        State-by-state payoff, length ``Omega``.

    Raises:
        ValueError / TypeError: malformed ``D`` or ``theta``, or ``len(theta) != N``.
    """
    M = to_matrix(D)
    return _matvec(M, _vector_of_length(theta, len(M[0]), "theta"))


def cost(s: object, theta: object) -> Fraction:
    """Portfolio cost ``s . theta`` (both length ``N``).

    Raises:
        ValueError / TypeError: malformed input or ``len(s) != len(theta)``.
    """
    prices = to_vector(s)
    return _dot(prices, _vector_of_length(theta, len(prices), "theta"))


# ------------------------------------------------------------------------------ completeness
def rank(D: object) -> int:
    """Exact rank of ``D`` (number of pivots in its reduced row-echelon form)."""
    M = to_matrix(D)
    return len(_rref(M, len(M[0]))[1])


def is_complete(D: object) -> bool:
    """Complete market: ``rank D = Omega`` (every payoff in ``R^Omega`` is attainable, section 5.5)."""
    M = to_matrix(D)
    return rank(M) == len(M)


def left_null_space(D: object) -> tuple[Vector, ...]:
    """Basis of the unhedgeable directions ``{n : n D = 0}`` (row vectors of length ``Omega``).

    Equivalently the null space of ``D^T``. It is empty exactly when the market is complete. A payoff
    ``d`` is attainable iff ``n . d = 0`` for every basis vector ``n`` (W7). Basis vectors are not
    normalised; any non-zero rescaling spans the same space.
    """
    return _null_space(_transpose(to_matrix(D)))


# ------------------------------------------------------------------------------ state prices
def state_prices(D: object, s: object) -> Vector | None:
    """State prices ``psi`` with ``psi D = s``, when ``rank D = Omega``.

    Computes the book's eq. (5.14), ``psi = s D^T (D D^T)^-1``, by solving the ``Omega x Omega``
    system ``(D D^T) psi^T = D s^T`` exactly, then performs the mandatory verification ``psi D = s``.
    With ``rank D = Omega``, ``D D^T`` is invertible and (5.14) is the only candidate, so:

    * verification passes: ``psi`` is returned, even if it is not strictly positive (positivity is
      the separate no-arbitrage check of Theorem 5.1; W6, Problem 5.4);
    * verification fails: no ``psi`` solves ``psi D = s`` (e.g. a redundant asset priced
      inconsistently, W1); ``None`` is returned.

    Args:
        D: ``Omega x N`` payoff matrix.
        s: price row, length ``N``.

    Raises:
        IncompleteMarketError: ``rank D < Omega``; state prices are not unique (section 5.5).
        ValueError / TypeError: malformed input or ``len(s) != N``.
    """
    M = to_matrix(D)
    prices = _vector_of_length(s, len(M[0]), "s")
    n_states = len(M)
    r = rank(M)
    if r < n_states:
        raise IncompleteMarketError(
            f"rank D = {r} < {n_states} states: state prices are not unique in an incomplete market"
        )
    gram = tuple(tuple(_dot(M[i], M[j]) for j in range(n_states)) for i in range(n_states))  # D D^T
    psi = _solve(gram, _matvec(M, prices))  # (D D^T) psi^T = D s^T
    if psi is None:  # unreachable: D D^T is invertible when rank D = Omega
        raise ArithmeticError("D D^T is singular although rank D = number of states")
    if _vecmat(psi, M) != prices:
        return None
    return psi


# ------------------------------------------------------------------------------ replication
def replicate(D: object, d: object, columns: Sequence[int] | None = None) -> Vector | None:
    """A portfolio ``theta`` with ``D theta = d`` exactly, or ``None`` if ``d`` is not attainable.

    Never returns an approximation (no least squares): ``None`` means no exact solution exists.

    * ``columns=None``: any exact solution. When several exist (``rank D < N``), the basic solution
      on the first linearly independent columns is returned (other entries zero).
    * ``columns=(i, j, ...)``: only those assets may be used; all other entries are zero. The chosen
      columns must be linearly independent (a basis), else ``ValueError``; the solution in that
      basis is then unique, and ``None`` is returned if ``d`` is outside their span.

    Args:
        D: ``Omega x N`` payoff matrix.
        d: target payoff, length ``Omega``.
        columns: optional distinct asset indices in ``range(N)``.

    Raises:
        ValueError / TypeError: malformed input, ``len(d) != Omega``, invalid or dependent columns.
    """
    M = to_matrix(D)
    target = _vector_of_length(d, len(M), "d")
    n_assets = len(M[0])
    if columns is None:
        return _solve(M, target)

    if isinstance(columns, (str, bytes)) or not isinstance(columns, Sequence) or len(columns) == 0:
        raise ValueError("columns must be a non-empty sequence of asset indices")
    cols: list[int] = []
    for c in columns:
        if isinstance(c, bool) or not isinstance(c, int) or not 0 <= c < n_assets:
            raise ValueError(f"column {c!r} is not an asset index in range({n_assets})")
        cols.append(c)
    if len(set(cols)) != len(cols):
        raise ValueError(f"columns {cols} contain duplicates")
    sub = tuple(tuple(row[c] for c in cols) for row in M)
    if rank(sub) < len(cols):
        raise ValueError(f"columns {cols} are linearly dependent (singular basis)")
    sub_theta = _solve(sub, target)
    if sub_theta is None:
        return None
    theta = [Fraction(0)] * n_assets
    for c, value in zip(cols, sub_theta, strict=True):
        theta[c] = value
    return tuple(theta)


def price_by_replication(D: object, s: object, d: object) -> Fraction:
    """Cost ``s . theta`` of a portfolio replicating ``d`` (section 5.5).

    The cost is the same for every replicating portfolio when ``s`` lies in the row space of ``D``
    (quick calculation 5.12): two replicating portfolios differ by ``z`` with ``D z = 0``, and
    ``s . z = 0`` is then required. This is checked exactly, so an ambiguous cost is never returned.

    Raises:
        NotAttainableError: ``d`` is not in the span of the columns of ``D``.
        InconsistentPricesError: replication is not unique and ``s . z != 0`` for some ``D z = 0``
            (prices not of the form ``psi D``: an arbitrage).
        ValueError / TypeError: malformed input or shape mismatch.
    """
    M = to_matrix(D)
    prices = _vector_of_length(s, len(M[0]), "s")
    theta = replicate(M, d)
    if theta is None:
        raise NotAttainableError("the payoff cannot be replicated with the traded assets")
    for z in _null_space(M):
        if _dot(prices, z) != 0:
            raise InconsistentPricesError(
                "replicating portfolios have different costs: prices are not psi D for any psi"
            )
    return _dot(prices, theta)


def price_by_state_prices(psi: object, d: object) -> Fraction:
    """State-price valuation ``psi . d`` (both length ``Omega``)."""
    psi_v = to_vector(psi)
    return _dot(psi_v, _vector_of_length(d, len(psi_v), "d"))


def price_by_risk_neutral(q: object, r: object, d: object) -> Fraction:
    """Risk-neutral valuation ``E_Q[d] / (1 + r) = (sum_omega q_omega d_omega) / (1 + r)`` (eq. 5.57).

    Args:
        q: risk-neutral probabilities, length ``Omega``; strictly positive and summing to 1 exactly.
        r: risk-free rate with ``1 + r > 0``.
        d: payoff, length ``Omega``.

    Raises:
        ValueError / TypeError: malformed input, shape mismatch, ``q`` not a strictly positive
            probability vector, or ``1 + r <= 0``.
    """
    q_v = to_vector(q)
    d_v = _vector_of_length(d, len(q_v), "d")
    r_f = to_vector([r])[0]
    _require_strictly_positive(q_v, "q")
    if sum(q_v, Fraction(0)) != 1:
        raise ValueError(f"q sums to {sum(q_v, Fraction(0))}, not exactly 1")
    if 1 + r_f <= 0:
        raise ValueError(f"1 + r = {1 + r_f} must be positive")
    return _dot(q_v, d_v) / (1 + r_f)


@dataclass(frozen=True)
class PriceResult:
    """Both valuations of one payoff in a complete market; equal whenever ``s = psi D``."""

    replication_cost: Fraction
    state_price_value: Fraction


def price_security(D: object, s: object, d: object) -> PriceResult:
    """Price ``d`` by replication (``s . theta``) and by state prices (``psi . d``) in a complete market.

    Raises:
        IncompleteMarketError: ``rank D < Omega``.
        InconsistentPricesError: no ``psi`` solves ``psi D = s``.
        ValueError / TypeError: malformed input or shape mismatch.
    """
    M = to_matrix(D)
    psi = state_prices(M, s)
    if psi is None:
        raise InconsistentPricesError("no state-price vector solves psi D = s")
    return PriceResult(
        replication_cost=price_by_replication(M, s, d),
        state_price_value=price_by_state_prices(psi, d),
    )


# ------------------------------------------------------------------------------ risk-neutral quantities
def risk_free_rate(psi: object) -> Fraction:
    """Risk-free rate from ``1 + r = 1 / sum(psi)`` (eq. 5.54).

    Raises:
        ValueError: ``sum(psi) <= 0`` (the rate is undefined).
    """
    total = sum(to_vector(psi), Fraction(0))
    if total <= 0:
        raise ValueError(f"sum of state prices is {total}; the risk-free rate needs a positive sum")
    return 1 / total - 1


def risk_neutral_probabilities(psi: object) -> Vector:
    """Risk-neutral probabilities ``q = psi / sum(psi)`` (eq. 5.55).

    Raises:
        ValueError: ``psi`` is not strictly positive (``q`` would not be a measure equivalent to the
            true probabilities).
    """
    psi_v = to_vector(psi)
    _require_strictly_positive(psi_v, "psi")
    total = sum(psi_v, Fraction(0))
    return tuple(x / total for x in psi_v)


def sdf(psi: object, p: object) -> Vector:
    """Stochastic discount factor ``M_omega = psi_omega / p_omega`` (so ``E_p[M d] = psi . d``).

    Args:
        psi: state prices, length ``Omega`` (not required to be positive: a non-positive ``M``
            diagnoses arbitrageable quotes).
        p: true probabilities, length ``Omega``; strictly positive and summing to 1 exactly.

    Raises:
        ValueError / TypeError: malformed input, shape mismatch, or ``p`` not a strictly positive
            probability vector.
    """
    psi_v = to_vector(psi)
    p_v = _vector_of_length(p, len(psi_v), "p")
    _require_strictly_positive(p_v, "p")
    if sum(p_v, Fraction(0)) != 1:
        raise ValueError(f"p sums to {sum(p_v, Fraction(0))}, not exactly 1")
    return tuple(a / b for a, b in zip(psi_v, p_v, strict=True))
