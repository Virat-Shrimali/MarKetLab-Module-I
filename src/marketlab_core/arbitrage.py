"""Arbitrage: the exact claim checker, an LP-assisted finder, and exact price bounds.

Conventions (AGENTS.md section 4): ``D`` is ``Omega x N`` (rows are states), ``s`` is the price row
(length ``N``), ``theta`` / ``eta`` is a portfolio (length ``N``), ``psi`` a state-price row
(length ``Omega``).

Definition (book eqs. 5.15, 5.18). A portfolio ``eta`` is an arbitrage iff

    s . eta <= 0,   D eta >= 0 (every state),   and at least one of these inequalities is strict.

Fundamental theorem (Theorem 5.1): no arbitrage  <=>  some ``psi >> 0`` (strictly positive) has
``psi D = s``. A ``psi`` with a zero entry does not count.

Exactness policy:

* :func:`check_claim`, :func:`is_arbitrage_free` and :func:`price_bounds` use only exact
  ``Fraction`` arithmetic. The last two enumerate the vertices and extreme rays of the polyhedron
  ``P = {psi >= 0 : psi D = s}`` (one exact linear solve per subset of states).
* :func:`find_arbitrage` decides existence exactly first. It then uses ``scipy.optimize.linprog``
  (HiGHS) only to *search* for a portfolio, rebuilds the LP vertex exactly from its active
  constraints, and verifies it with :func:`check_claim`; if that fails it falls back to an exact
  vertex enumeration. A float never decides a verdict and a float is never returned.

Numerical limitation: vertex enumeration costs ``2^Omega`` exact solves, so the exact routines are
limited to ``MAX_ENUMERATION_STATES`` states (Module 1 has 4).
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations

# SciPy ships no type stubs; scipy-stubs would be a new dependency (owner approval). linprog's
# result is only read for .status and .x, which are converted to float/Fraction immediately.
from scipy.optimize import linprog  # type: ignore[import-untyped]

from marketlab_core.economy import to_fraction, to_matrix, to_vector
from marketlab_core.pricing import _solve, rank, replicate

__all__ = [
    "MAX_ENUMERATION_STATES",
    "ArbitrageError",
    "ClaimVerdict",
    "PriceBounds",
    "check_claim",
    "find_arbitrage",
    "is_arbitrage_free",
    "price_bounds",
]

Vector = tuple[Fraction, ...]
Matrix = tuple[Vector, ...]

# 2^12 = 4096 exact solves per enumeration: fast in pure Python. Module 1 needs Omega = 4.
MAX_ENUMERATION_STATES = 12

# Used ONLY to pick which LP constraints look active at the HiGHS solution, so the vertex can be
# rebuilt exactly. 1e-7 matches HiGHS's default primal feasibility tolerance (constraint residuals
# of feasible solutions are within it). A wrong pick cannot produce a wrong answer: the rebuilt
# portfolio is verified exactly, and the exact fallback search runs if verification fails.
LP_ACTIVE_TOL = 1e-7

# Cap on the exact fallback search (number of N-subsets of the box-LP constraints). For Omega = N = 4
# there are C(13, 4) = 715 candidates.
MAX_FALLBACK_CANDIDATES = 200_000


class ArbitrageError(ValueError):
    """The prices admit an arbitrage (no strictly positive ``psi`` solves ``psi D = s``)."""


# ------------------------------------------------------------------------------------- helpers
def _matvec(A: Matrix, x: Vector) -> Vector:
    return tuple(sum((a * b for a, b in zip(row, x, strict=True)), Fraction(0)) for row in A)


def _dot(a: Vector, b: Vector) -> Fraction:
    return sum((x * y for x, y in zip(a, b, strict=True)), Fraction(0))


def _vector_of_length(x: object, length: int, what: str) -> Vector:
    v = to_vector(x)
    if len(v) != length:
        raise ValueError(f"{what} has {len(v)} entries, expected {length}")
    return v


def _human(x: Fraction, signed: bool = False) -> str:
    """Exact human-readable number: a short decimal when ``x`` has at most 6 decimal places
    (``-7/10 -> "-0.7"``), otherwise the exact fraction (``"1/3"``). Never rounds."""
    sign = "-" if x < 0 else ("+" if signed and x > 0 else "")
    num, den = abs(x.numerator), x.denominator
    for places in range(7):
        if (10**places) % den == 0:
            scaled = num * (10**places // den)
            whole, frac = divmod(scaled, 10**places)
            text = (
                str(whole) if places == 0 else f"{whole}.{frac:0{places}d}".rstrip("0").rstrip(".")
            )
            return sign + text
    return f"{sign}{num}/{den}"


# ------------------------------------------------------------------------------------- the checker
@dataclass(frozen=True)
class ClaimVerdict:
    """Exact verdict on an arbitrage claim.

    Attributes:
        valid: ``True`` iff the portfolio is an arbitrage (eqs. 5.15 + 5.18).
        cost: ``s . theta``.
        payoff: ``D theta``, one entry per state.
        failed_conditions: ``"cost"`` (cost > 0), ``"payoff:<state>"`` (negative payoff in that
            state, in state order), ``"no_gain"`` (cost = 0 and every payoff = 0). Empty iff valid.
        reason: plain-language explanation of the failed conditions, ``None`` iff valid.
    """

    valid: bool
    cost: Fraction
    payoff: Vector
    failed_conditions: tuple[str, ...]
    reason: str | None


def check_claim(
    D: object, s: object, theta: object, state_names: Sequence[str] | None = None
) -> ClaimVerdict:
    """Decide exactly whether ``theta`` is an arbitrage at prices ``s``.

    Valid iff ``cost = s . theta <= 0``, every ``(D theta)_omega >= 0``, and
    ``cost < 0 or some (D theta)_omega > 0``. Pure ``Fraction`` arithmetic: no solver, no tolerance.
    Works for any ``D`` (square, wide, tall or singular).

    Args:
        D: ``Omega x N`` payoff matrix.
        s: price row, length ``N``.
        theta: claimed portfolio, length ``N``.
        state_names: optional names used in ``failed_conditions`` and ``reason``; defaults to
            ``"state 1"`` ... ``"state Omega"``.

    Raises:
        ValueError / TypeError: malformed input or shape mismatch (never a verdict on bad input).
    """
    M = to_matrix(D)
    n_states, n_assets = len(M), len(M[0])
    prices = _vector_of_length(s, n_assets, "s")
    portfolio = _vector_of_length(theta, n_assets, "theta")
    if state_names is None:
        names = tuple(f"state {w + 1}" for w in range(n_states))
    else:
        if isinstance(state_names, str) or len(state_names) != n_states:
            raise ValueError(f"state_names must list {n_states} names")
        names = tuple(str(n) for n in state_names)

    total_cost = _dot(prices, portfolio)
    pays = _matvec(M, portfolio)

    failed: list[str] = []
    reasons: list[str] = []
    if total_cost > 0:
        failed.append("cost")
        reasons.append(f"the portfolio costs {_human(total_cost, signed=True)} today")
    for w, x in enumerate(pays):
        if x < 0:
            failed.append(f"payoff:{names[w]}")
            reasons.append(f"it pays {_human(x)} in {names[w]}")
    if not failed and total_cost == 0 and all(x == 0 for x in pays):
        failed.append("no_gain")
        reasons.append("it costs nothing and pays nothing in every state, so there is no gain")

    if not failed:
        return ClaimVerdict(True, total_cost, pays, (), None)
    reason = "Not an arbitrage: " + "; ".join(reasons) + "."
    return ClaimVerdict(False, total_cost, pays, tuple(failed), reason)


# ------------------------------------------------------------------------------------- exact polyhedra
def _basic_solutions(rows: Matrix, rhs: Vector) -> Iterator[Vector]:
    """Vertices of ``{x >= 0 : x A = rhs}`` where ``A`` (``rows``) is ``m x k``.

    Every vertex is a basic feasible solution: supported on a subset ``B`` of indices whose rows
    ``A_B`` are linearly independent, with ``x_B A_B = rhs``. Subsets are visited by size, then
    lexicographically, so the output order is deterministic. Duplicates are skipped.
    """
    m = len(rows)
    seen: set[Vector] = set()
    for size in range(m + 1):
        for support in combinations(range(m), size):
            if size == 0:
                if any(r != 0 for r in rhs):
                    continue
                x: Vector = tuple(Fraction(0) for _ in range(m))
            else:
                sub = tuple(rows[i] for i in support)
                if rank(sub) < size:
                    continue
                # x_B A_B = rhs  <=>  A_B^T x_B^T = rhs^T  (k equations, |B| unknowns)
                transposed = tuple(tuple(sub[i][j] for i in range(size)) for j in range(len(rhs)))
                sol = _solve(transposed, rhs)
                if sol is None or any(v < 0 for v in sol):
                    continue
                full = [Fraction(0)] * m
                for i, v in zip(support, sol, strict=True):
                    full[i] = v
                x = tuple(full)
            if x not in seen:
                seen.add(x)
                yield x


def _vertices_and_rays(M: Matrix, prices: Vector) -> tuple[list[Vector], list[Vector]]:
    """Vertices and extreme rays of ``P = {psi >= 0 : psi D = s}``.

    Rays are the directions ``r >= 0, r D = 0, r != 0``, normalised by ``sum(r) = 1``; extreme rays
    are the vertices of ``{r >= 0 : r [D | 1] = (0, ..., 0, 1)}``.
    """
    if len(M) > MAX_ENUMERATION_STATES:
        raise ValueError(
            f"{len(M)} states exceed MAX_ENUMERATION_STATES = {MAX_ENUMERATION_STATES} "
            "for exact vertex enumeration"
        )
    vertices = list(_basic_solutions(M, prices))
    with_sum = tuple(row + (Fraction(1),) for row in M)
    rays = list(_basic_solutions(with_sum, tuple(Fraction(0) for _ in prices) + (Fraction(1),)))
    return vertices, rays


def _strictly_positive_psi_exists(M: Matrix, prices: Vector) -> bool:
    """Theorem 5.1 test, exactly: is there ``psi >> 0`` with ``psi D = s``?

    ``P`` is convex, so a strictly positive point exists iff ``P`` is non-empty and every coordinate
    is positive at some vertex or along some extreme ray (average such points, adding rays to a
    vertex, to get a point positive in every coordinate).
    """
    vertices, rays = _vertices_and_rays(M, prices)
    if not vertices:
        return False
    return all(any(p[w] > 0 for p in vertices + rays) for w in range(len(M)))


def is_arbitrage_free(D: object, s: object) -> bool:
    """``True`` iff some ``psi >> 0`` solves ``psi D = s`` (Theorem 5.1), decided exactly.

    Raises:
        ValueError / TypeError: malformed input, shape mismatch, or more than
            ``MAX_ENUMERATION_STATES`` states.
    """
    M = to_matrix(D)
    return _strictly_positive_psi_exists(M, _vector_of_length(s, len(M[0]), "s"))


# ------------------------------------------------------------------------------------- the finder
def find_arbitrage(D: object, s: object, bound: object = 1) -> Vector | None:
    """An arbitrage portfolio with ``|theta_i| <= bound``, or ``None`` if the prices are arbitrage-free.

    Steps:

    1. Decide existence exactly with :func:`is_arbitrage_free`; return ``None`` if no arbitrage.
    2. Search with the LP  ``maximise  -s.theta + sum_omega (D theta)_omega``  subject to
       ``D theta >= 0``, ``s.theta <= 0``, ``-bound <= theta_i <= bound``. Every objective term is
       ``>= 0`` on the feasible set, so the optimum is ``> 0`` exactly when an arbitrage exists
       (box-scaled). ``linprog`` minimises, so the objective passed is the NEGATION,
       ``c = s - 1^T D``.
    3. Rebuild the LP vertex exactly: solve the active constraints (residual within
       ``LP_ACTIVE_TOL``) in ``Fraction`` arithmetic, then verify with :func:`check_claim` and the box.
    4. If step 3 fails, run an exact search over all vertices of the same polytope.

    Args:
        D: ``Omega x N`` payoff matrix.
        s: price row, length ``N``.
        bound: positive box bound on each position (default 1).

    Returns:
        A tuple of ``Fraction`` accepted by :func:`check_claim`, or ``None``.

    Raises:
        ValueError / TypeError: malformed input, shape mismatch, ``bound <= 0``, or too many states.
    """
    M = to_matrix(D)
    n_states, n_assets = len(M), len(M[0])
    prices = _vector_of_length(s, n_assets, "s")
    box = to_fraction(bound)
    if box <= 0:
        raise ValueError(f"bound must be positive, got {box}")
    if _strictly_positive_psi_exists(M, prices):
        return None

    # Constraints written as rows a with a . theta <= b, in a fixed order.
    rows: list[Vector] = [tuple(-x for x in M[w]) for w in range(n_states)]  # -D theta <= 0
    rhs: list[Fraction] = [Fraction(0)] * n_states
    rows.append(prices)  # s . theta <= 0
    rhs.append(Fraction(0))
    for i in range(n_assets):
        unit = tuple(Fraction(int(j == i)) for j in range(n_assets))
        rows.append(unit)  # theta_i <= bound
        rhs.append(box)
        rows.append(tuple(-x for x in unit))  # -theta_i <= bound
        rhs.append(box)
    gain_weights = tuple(
        -prices[n] + sum((M[w][n] for w in range(n_states)), Fraction(0)) for n in range(n_assets)
    )

    candidate = _lp_candidate(rows, rhs, gain_weights, n_states, n_assets, box)
    if candidate is not None and _is_valid_in_box(M, prices, candidate, box):
        return candidate
    return _exact_box_search(M, prices, rows, rhs, gain_weights, box)


def _is_valid_in_box(M: Matrix, prices: Vector, theta: Vector, box: Fraction) -> bool:
    return all(abs(x) <= box for x in theta) and check_claim(M, prices, theta).valid


def _lp_candidate(
    rows: list[Vector],
    rhs: list[Fraction],
    gain_weights: Vector,
    n_states: int,
    n_assets: int,
    box: Fraction,
) -> Vector | None:
    """Run HiGHS on the box LP and rebuild its vertex exactly from the active constraints.

    Floats exist only inside this function. ``linprog`` minimises ``c . theta``; we pass
    ``c = -gain_weights`` to MAXIMISE the gain. The box is passed as variable bounds and the other
    constraints as ``A_ub theta <= b_ub``. Returns ``None`` if the solver fails or the active set does
    not pin down a unique point.
    """
    first_box_row = n_states + 1
    result = linprog(
        c=[-float(g) for g in gain_weights],  # negated: linprog minimises, we maximise the gain
        A_ub=[[float(x) for x in row] for row in rows[:first_box_row]],
        b_ub=[float(b) for b in rhs[:first_box_row]],
        bounds=[(-float(box), float(box))] * n_assets,
        method="highs",
    )
    if result.status != 0 or result.x is None:
        return None
    x = [float(v) for v in result.x]
    scale = max(1.0, float(box))
    active = [
        i
        for i, (row, b) in enumerate(zip(rows, rhs, strict=True))
        if abs(sum(float(a) * v for a, v in zip(row, x, strict=True)) - float(b))
        <= LP_ACTIVE_TOL * scale * max(1.0, max(abs(float(a)) for a in row))
    ]
    if not active:
        return None
    A = tuple(rows[i] for i in active)
    if rank(A) < n_assets:
        return None
    return _solve(A, tuple(rhs[i] for i in active))


def _exact_box_search(
    M: Matrix,
    prices: Vector,
    rows: list[Vector],
    rhs: list[Fraction],
    gain_weights: Vector,
    box: Fraction,
) -> Vector:
    """Exact maximisation of the gain over all vertices of the box polytope (fallback for the LP).

    Each vertex is the unique solution of ``N`` linearly independent tight constraints. The polytope
    is bounded and, because an arbitrage exists (checked exactly by the caller), its best vertex has
    a strictly positive gain and is therefore a valid arbitrage.
    """
    n_assets = len(prices)
    if math.comb(len(rows), n_assets) > MAX_FALLBACK_CANDIDATES:
        raise ArithmeticError("LP vertex could not be verified and the exact fallback is too large")
    best: Vector | None = None
    best_gain = Fraction(0)
    for subset in combinations(range(len(rows)), n_assets):
        A = tuple(rows[i] for i in subset)
        if rank(A) < n_assets:
            continue
        theta = _solve(A, tuple(rhs[i] for i in subset))
        if theta is None:
            continue
        if any(_dot(row, theta) > b for row, b in zip(rows, rhs, strict=True)):
            continue  # infeasible
        gain = _dot(gain_weights, theta)
        if gain > best_gain:
            best, best_gain = theta, gain
    if best is None or not _is_valid_in_box(M, prices, best, box):
        # Unreachable when Theorem 5.1 holds: existence was established exactly beforehand.
        raise ArithmeticError("an arbitrage exists but no verified portfolio was found")
    return best


# ------------------------------------------------------------------------------------- price bounds
@dataclass(frozen=True)
class PriceBounds:
    """Arbitrage-free price range of a payoff: ``{psi . d : psi >> 0, psi D = s}``.

    ``lower`` / ``upper`` are exact; ``None`` means unbounded on that side. ``*_open`` is ``True``
    when the endpoint is not attained by any strictly positive ``psi`` (the range is then an open
    interval). An attainable payoff has ``lower == upper`` and both ends closed.
    """

    lower: Fraction | None
    upper: Fraction | None
    lower_open: bool
    upper_open: bool


def price_bounds(D: object, s: object, d: object) -> PriceBounds:
    """Exact range of arbitrage-free prices of payoff ``d`` given quotes ``s`` for the assets in ``D``.

    * Attainable ``d`` (``d = D theta``): every ``psi`` with ``psi D = s`` gives ``psi . d =
      s . theta``, so the range is the single closed point ``s . theta``.
    * Not attainable: ``psi . d`` is non-constant on the affine set ``{psi D = s}``. Because a
      ``psi >> 0`` exists, the strictly positive part of ``P = {psi >= 0 : psi D = s}`` is its relative
      interior, and a non-constant linear function maps it onto the OPEN interval
      ``(min_P psi.d, max_P psi.d)``. The extremes are taken over the vertices of ``P`` (an extreme
      ray ``r`` with ``r . d < 0`` / ``> 0`` makes that side unbounded, reported as ``None``).
      Endpoints are attained only by ``psi`` with a zero entry, so they are never reported closed.

    Args:
        D: ``Omega x N`` payoff matrix of the traded assets.
        s: their prices, length ``N``.
        d: payoff to price, length ``Omega``.

    Raises:
        ArbitrageError: no strictly positive ``psi`` solves ``psi D = s`` (W6, zero state price).
        ValueError / TypeError: malformed input, shape mismatch, or too many states.
    """
    M = to_matrix(D)
    prices = _vector_of_length(s, len(M[0]), "s")
    target = _vector_of_length(d, len(M), "d")
    vertices, rays = _vertices_and_rays(M, prices)
    if not vertices or not all(any(p[w] > 0 for p in vertices + rays) for w in range(len(M))):
        raise ArbitrageError(
            "these prices admit an arbitrage: no strictly positive state prices fit them"
        )

    theta = replicate(M, target)
    if theta is not None:
        price = _dot(prices, theta)
        return PriceBounds(price, price, False, False)

    values = [_dot(p, target) for p in vertices]
    ray_values = [_dot(r, target) for r in rays]
    lower = None if any(v < 0 for v in ray_values) else min(values)
    upper = None if any(v > 0 for v in ray_values) else max(values)
    return PriceBounds(lower, upper, True, True)
