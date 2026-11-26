"""Exchange equilibrium with CRRA agents in a complete market (book section 5.6, build document 5.3).

Model. Agent ``m`` has beliefs ``p_m`` (length ``Omega``, strictly positive, summing to 1),
endowment ``e0_m > 0`` today and ``e_m >= 0`` in the states, and utility

    U_m = u_m(c0) + beta * sum_omega p_m[omega] * u_m(c_omega),    u(c) = c^(1-g)/(1-g),  u = ln c if g = 1.

With complete markets every agent faces state prices ``psi`` and the budget
``c0 + psi . c = w_m = e0_m + psi . e_m``. The first-order conditions are

    beta * p_m[omega] * u'(c_omega) = psi_omega * u'(c0)   =>   c_omega = c0 * (beta p_m[omega] / psi_omega)^(1/g)

and the equilibrium ``psi`` makes every state market clear, ``sum_m c_m,omega = E_omega`` (today's
market then clears by Walras' law). Portfolios are ``theta_m = D^-1 (c_m - e_m)`` for an invertible
``Omega x Omega`` payoff matrix ``D`` (``D = I``: Arrow securities). Asset prices are ``s = psi D``.

Exactness policy (AGENTS.md section 5):

* Log utility (every ``g = 1``): exact ``Fraction`` closed form (a linear system in ``psi``).
* General CRRA: ``scipy.optimize.root`` on ``log psi`` (a documented numerical boundary); results
  are floats and are ALWAYS checked by :func:`verify_equilibrium` before being returned.
* :func:`welfare_optimum` and :func:`representative_agent_psi` are numerical (1-D root finding per
  good) and serve as independent Pareto checks (Theorem 5.3, complete markets only).

Incomplete-market equilibrium (``rank D < Omega``) is a stretch goal and is refused.

Scoring (``docs/game-rules.md`` section 6, ADR-013): :func:`crra_utility`,
:func:`certainty_equivalent` (realised, drawn state; used for round scores) and
:func:`expected_certainty_equivalent` (expected utility; debrief diagnostics). These return floats:
logarithms, exponentials and fractional powers are irrational, so an exact result does not exist.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

import numpy as np

# SciPy ships no type stubs; scipy-stubs would be a new dependency (owner approval).
from scipy.optimize import brentq, root  # type: ignore[import-untyped]

from marketlab_core.economy import to_fraction, to_matrix, to_vector
from marketlab_core.pricing import rank, replicate

__all__ = [
    "ROOT_VERIFY_TOL",
    "Agent",
    "Equilibrium",
    "EquilibriumError",
    "VerificationReport",
    "certainty_equivalent",
    "crra_utility",
    "expected_certainty_equivalent",
    "mrs_implied_psi",
    "representative_agent_psi",
    "solve_equilibrium",
    "verify_equilibrium",
    "welfare_optimum",
    "welfare_weights",
]

Number = Fraction | float
Vector = tuple[Fraction, ...]

# Default tolerance of verify_equilibrium for float (numerical) equilibria, relative to max(1, |target|).
# Exact (all-Fraction) equilibria are compared exactly and ignore it.
DEFAULT_VERIFY_TOL = 1e-9
# A numerical CRRA equilibrium must pass verify_equilibrium at this tolerance before it is returned.
# The root finder runs with xtol = ROOT_XTOL on log psi, about 1e-13 relative error in psi, so 1e-9
# leaves four orders of magnitude of margin while still rejecting a non-converged solution.
ROOT_VERIFY_TOL = 1e-9
ROOT_XTOL = 1e-13
# brentq tolerance on the log of a planner multiplier: close to double precision.
PLANNER_XTOL = 1e-14


class EquilibriumError(ValueError):
    """No verified equilibrium could be computed (solver failure or failed verification)."""


# ------------------------------------------------------------------------------------- agents
@dataclass(frozen=True)
class Agent:
    """A CRRA agent.

    Attributes:
        beliefs: subjective state probabilities, length ``Omega``; strictly positive, summing to 1.
        c0: endowment today; strictly positive (wealth stays positive at any ``psi >> 0``).
        endowment: state endowments ``e_m``, length ``Omega``; non-negative.
        gamma: relative risk aversion ``g > 0`` (``g = 1`` is log utility).

    Numbers are converted with :func:`marketlab_core.economy.to_fraction` and stored as Fractions.

    Raises:
        ValueError / TypeError: on any violated condition.
    """

    beliefs: Vector
    c0: Fraction
    endowment: Vector
    gamma: Fraction = Fraction(1)

    def __post_init__(self) -> None:
        beliefs = to_vector(self.beliefs)
        endowment = to_vector(self.endowment)
        c0 = to_fraction(self.c0)
        gamma = to_fraction(self.gamma)
        if any(b <= 0 for b in beliefs):
            raise ValueError(f"beliefs must be strictly positive, got {beliefs}")
        if sum(beliefs, Fraction(0)) != 1:
            raise ValueError(f"beliefs sum to {sum(beliefs, Fraction(0))}, not exactly 1")
        if len(endowment) != len(beliefs):
            raise ValueError(
                f"endowment has {len(endowment)} states but beliefs have {len(beliefs)}"
            )
        if any(e < 0 for e in endowment):
            raise ValueError(f"state endowments must be non-negative, got {endowment}")
        if c0 <= 0:
            raise ValueError(f"c0 endowment must be strictly positive, got {c0}")
        if gamma <= 0:
            raise ValueError(f"gamma must be strictly positive (risk-averse CRRA), got {gamma}")
        object.__setattr__(self, "beliefs", beliefs)
        object.__setattr__(self, "endowment", endowment)
        object.__setattr__(self, "c0", c0)
        object.__setattr__(self, "gamma", gamma)


@dataclass(frozen=True)
class Equilibrium:
    """An equilibrium allocation.

    Attributes:
        psi: state prices, length ``Omega``.
        wealth: ``w_m = e0_m + psi . e_m`` per agent.
        consumption: per agent ``(c0, c_1, ..., c_Omega)``.
        theta: per agent ``D^-1 (c_states - e)``, length ``N = Omega``.

    Exact Fractions for log utility, floats for the numerical CRRA solution.
    """

    psi: tuple[Number, ...]
    wealth: tuple[Number, ...]
    consumption: tuple[tuple[Number, ...], ...]
    theta: tuple[tuple[Number, ...], ...]


@dataclass(frozen=True)
class VerificationReport:
    """Result of :func:`verify_equilibrium`; ``ok`` is the conjunction of all checks."""

    clears_today: bool
    clears_states: bool
    equal_mrs: bool
    net_trade_zero: bool
    budgets_hold: bool
    trades_match_consumption: bool
    ok: bool


# ------------------------------------------------------------------------------------- validation
def _validate_economy(
    agents: Sequence[Agent], D: object, beta: object
) -> tuple[list[Agent], tuple[tuple[Fraction, ...], ...], Fraction]:
    """Common checks: agents, aggregate endowment, beta, and an invertible square payoff matrix."""
    if isinstance(agents, (str, bytes)) or not isinstance(agents, Sequence) or len(agents) == 0:
        raise ValueError("agents must be a non-empty sequence of Agent")
    ags = list(agents)
    if not all(isinstance(a, Agent) for a in ags):
        raise TypeError("every agent must be an Agent")
    n_states = len(ags[0].beliefs)
    if any(len(a.beliefs) != n_states for a in ags):
        raise ValueError("all agents must have the same number of states")
    for w in range(n_states):
        if sum((a.endowment[w] for a in ags), Fraction(0)) <= 0:
            raise ValueError(
                f"aggregate endowment in state {w + 1} is zero: its state price is undefined "
                "(no equilibrium); reject this lobby"
            )
    b = to_fraction(beta)
    if b <= 0:
        raise ValueError(f"beta must be strictly positive, got {b}")

    if D is None:
        M = tuple(tuple(Fraction(int(i == j)) for j in range(n_states)) for i in range(n_states))
    else:
        M = to_matrix(D)
        if len(M) != n_states:
            raise ValueError(f"D has {len(M)} rows but agents have {n_states} states")
        if rank(M) < n_states:
            raise NotImplementedError(
                "rank D < number of states: incomplete-market equilibrium is not implemented (stretch goal)"
            )
        if len(M[0]) != n_states:
            raise ValueError(
                "D must be square: redundant assets make equilibrium portfolios non-unique"
            )
    return ags, M, b


# ------------------------------------------------------------------------------------- solvers
def solve_equilibrium(
    agents: Sequence[Agent], D: object = None, beta: object = 1, method: str = "auto"
) -> Equilibrium:
    """Compute the complete-market equilibrium.

    Args:
        agents: the agents (see :class:`Agent`).
        D: ``Omega x Omega`` invertible payoff matrix, or ``None`` for Arrow securities (``D = I``).
            ``psi`` does not depend on ``D``; only the portfolios ``theta`` do.
        beta: common time-preference factor ``e^(-rho T) > 0``.
        method: ``"closed_form"`` (exact, log utility only), ``"root"`` (numerical, any ``g``), or
            ``"auto"`` (closed form if every ``g = 1``, else root).

    Returns:
        :class:`Equilibrium` (exact for the closed form; floats for ``"root"``, verified with
        :func:`verify_equilibrium` at ``ROOT_VERIFY_TOL`` before returning).

    Raises:
        ValueError: invalid agents, beta or method; zero aggregate endowment in some state;
            closed form requested for non-log agents; non-square ``D``.
        NotImplementedError: ``rank D < Omega`` (incomplete market).
        EquilibriumError: the numerical solver failed or its result did not verify.
    """
    ags, M, b = _validate_economy(agents, D, beta)
    all_log = all(a.gamma == 1 for a in ags)
    if method == "auto":
        method = "closed_form" if all_log else "root"
    if method == "closed_form":
        if not all_log:
            raise ValueError("the closed form needs log utility (gamma = 1) for every agent")
        return _closed_form(ags, M, b)
    if method == "root":
        return _root(ags, M, b)
    raise ValueError(f"unknown method {method!r}; use 'auto', 'closed_form' or 'root'")


def _log_psi(ags: list[Agent], beta: Fraction) -> Vector:
    """Exact log-utility state prices.

    With ``c0_m = w_m / (1 + beta)`` and ``c_m,omega = beta p_m[omega] w_m / ((1 + beta) psi_omega)``,
    clearing state ``omega`` gives the linear system ``A psi = b``:

        (1 + beta) E_omega psi_omega - beta * sum_nu (sum_m p_m[omega] e_m[nu]) psi_nu
            = beta * sum_m p_m[omega] e0_m.

    ``A`` has non-positive off-diagonal entries and column sums ``E_nu > 0``, so it is a nonsingular
    M-matrix with ``A^-1 >= 0``; with ``b >> 0`` (beliefs and ``e0`` strictly positive) this gives
    ``psi >> 0``. Positivity is nevertheless checked exactly.
    """
    n = len(ags[0].beliefs)
    E = [sum((a.endowment[w] for a in ags), Fraction(0)) for w in range(n)]
    A = tuple(
        tuple(
            (1 + beta) * E[w] * int(w == v)
            - beta * sum((a.beliefs[w] * a.endowment[v] for a in ags), Fraction(0))
            for v in range(n)
        )
        for w in range(n)
    )
    rhs = tuple(beta * sum((a.beliefs[w] * a.c0 for a in ags), Fraction(0)) for w in range(n))
    psi = replicate(A, rhs)  # exact solve of A psi = rhs (A is square and nonsingular)
    if psi is None or any(x <= 0 for x in psi):
        raise EquilibriumError("log-utility state prices are not strictly positive")  # unreachable
    return psi


def _closed_form(
    ags: list[Agent], M: tuple[tuple[Fraction, ...], ...], beta: Fraction
) -> Equilibrium:
    psi = _log_psi(ags, beta)
    n = len(psi)
    wealth: list[Fraction] = []
    consumption: list[tuple[Fraction, ...]] = []
    thetas: list[tuple[Fraction, ...]] = []
    for a in ags:
        w = a.c0 + sum((psi[k] * a.endowment[k] for k in range(n)), Fraction(0))
        c0 = w / (1 + beta)
        states = tuple(beta * a.beliefs[k] * c0 / psi[k] for k in range(n))
        theta = replicate(M, tuple(states[k] - a.endowment[k] for k in range(n)))
        if theta is None:  # unreachable: M is square and invertible
            raise EquilibriumError("payoff matrix could not reproduce the net trade")
        wealth.append(w)
        consumption.append((c0, *states))
        thetas.append(theta)
    return Equilibrium(tuple(psi), tuple(wealth), tuple(consumption), tuple(thetas))


def _crra_allocation(
    ags: list[Agent], psi: np.ndarray, beta: float
) -> tuple[list[float], list[list[float]]]:
    """Demand at prices ``psi`` (floats): ``c_omega = c0 (beta p_omega/psi_omega)^(1/g)``,
    ``c0 = w / (1 + sum_omega psi_omega (beta p_omega/psi_omega)^(1/g))``."""
    wealth: list[float] = []
    consumption: list[list[float]] = []
    for a in ags:
        p = np.array([float(x) for x in a.beliefs])
        e = np.array([float(x) for x in a.endowment])
        ratios = (beta * p / psi) ** (1.0 / float(a.gamma))
        w = float(a.c0) + float(psi @ e)
        c0 = w / (1.0 + float(psi @ ratios))
        wealth.append(w)
        consumption.append([c0, *(c0 * ratios).tolist()])
    return wealth, consumption


def _root(ags: list[Agent], M: tuple[tuple[Fraction, ...], ...], beta: Fraction) -> Equilibrium:
    """Numerical CRRA equilibrium: solve the ``Omega`` state-clearing equations in ``x = log psi``.

    The unknown is ``log psi`` so that ``psi`` stays strictly positive; residuals are relative,
    ``(sum_m c_m,omega - E_omega) / E_omega``. The start is the exact log-utility ``psi`` for the same
    beliefs and endowments. The result is verified before being returned.
    """
    n = len(ags[0].beliefs)
    E = np.array([float(sum((a.endowment[w] for a in ags), Fraction(0))) for w in range(n)])
    b = float(beta)

    def residual(x: np.ndarray) -> np.ndarray:
        _, cons = _crra_allocation(ags, np.exp(x), b)
        demand = np.array([sum(c[1 + w] for c in cons) for w in range(n)])
        out: np.ndarray = (demand - E) / E
        return out

    x0 = np.log(np.array([float(v) for v in _log_psi(ags, beta)]))
    sol = root(residual, x0, method="hybr", options={"xtol": ROOT_XTOL})
    if not sol.success:
        raise EquilibriumError(f"numerical equilibrium did not converge: {sol.message}")
    psi = np.exp(np.asarray(sol.x, dtype=float))
    wealth, consumption = _crra_allocation(ags, psi, b)
    Dm = np.array([[float(x) for x in row] for row in M])
    thetas = [
        tuple(
            float(v)
            for v in np.linalg.solve(
                Dm, np.array(c[1:]) - np.array([float(x) for x in a.endowment])
            )
        )
        for a, c in zip(ags, consumption, strict=True)
    ]
    eq = Equilibrium(
        psi=tuple(float(v) for v in psi),
        wealth=tuple(wealth),
        consumption=tuple(tuple(c) for c in consumption),
        theta=tuple(thetas),
    )
    report = verify_equilibrium(ags, eq, D=M, beta=beta, tol=ROOT_VERIFY_TOL)
    if not report.ok:
        raise EquilibriumError(f"numerical equilibrium failed verification: {report}")
    return eq


# ------------------------------------------------------------------------------------- verification
def _is_exact(*values: object) -> bool:
    return all(type(v) is Fraction for v in values)


def _close(a: Number, b: Number, tol: float) -> bool:
    """Exact equality for Fractions; otherwise ``|a - b| <= tol * max(1, |b|)``."""
    if type(a) is Fraction and type(b) is Fraction:
        return a == b
    return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(b)))


def _power(x: Number, g: Fraction) -> Number:
    """``x ** g``: exact for a Fraction base and integer ``g``, float otherwise."""
    if type(x) is Fraction and g.denominator == 1:
        return x ** int(g)
    return math.pow(float(x), float(g))  # float ** float is typed Any (complex for x < 0)


def mrs_implied_psi(
    agent: Agent, consumption: Sequence[Number], beta: object = 1
) -> tuple[Number, ...]:
    """State prices implied by one agent's first-order conditions at a consumption plan.

    ``psi_omega = beta * p_omega * u'(c_omega) / u'(c0) = beta * p_omega * (c0 / c_omega)^g``.
    Exact when the plan is in Fractions and ``g`` is an integer; floats otherwise.

    Args:
        agent: the agent.
        consumption: ``(c0, c_1, ..., c_Omega)``, all strictly positive.
        beta: time-preference factor.

    Raises:
        ValueError: wrong length or non-positive consumption (marginal utility undefined).
    """
    b = to_fraction(beta)
    n = len(agent.beliefs)
    if len(consumption) != n + 1:
        raise ValueError(f"consumption must have {n + 1} entries (c0 and {n} states)")
    if any(float(c) <= 0 for c in consumption):
        raise ValueError("marginal utility needs strictly positive consumption")
    c0 = consumption[0]
    out: list[Number] = []
    for k in range(n):
        ck = consumption[1 + k]
        ratio: Number = c0 / ck if _is_exact(c0, ck) else float(c0) / float(ck)
        factor = _power(ratio, agent.gamma)
        if type(factor) is Fraction:
            out.append(b * agent.beliefs[k] * factor)
        else:
            out.append(float(b) * float(agent.beliefs[k]) * float(factor))
    return tuple(out)


def verify_equilibrium(
    agents: Sequence[Agent],
    eq: Equilibrium,
    D: object = None,
    beta: object = 1,
    tol: float = DEFAULT_VERIFY_TOL,
) -> VerificationReport:
    """Check that ``eq`` is an equilibrium of ``agents``.

    Checks (exact when every quantity involved is a Fraction; otherwise within ``tol`` relative to
    ``max(1, |target|)``):

    * ``clears_today``: ``sum_m c0_m = sum_m e0_m``.
    * ``clears_states``: ``sum_m c_m,omega = E_omega`` for every state.
    * ``equal_mrs``: every agent's :func:`mrs_implied_psi` equals ``eq.psi``.
    * ``net_trade_zero``: ``sum_m theta_m = 0`` for every asset (eq. 5.33).
    * ``budgets_hold``: ``w_m = e0_m + psi . e_m`` and ``c0_m + psi . c_m = w_m``.
    * ``trades_match_consumption``: ``D theta_m = c_m - e_m`` in every state.

    Raises:
        ValueError: shapes of ``eq`` do not match the agents.
    """
    ags, M, b = _validate_economy(agents, D, beta)
    n, k = len(ags[0].beliefs), len(ags)
    if (
        len(eq.psi) != n
        or len(eq.wealth) != k
        or len(eq.consumption) != k
        or len(eq.theta) != k
        or any(len(c) != n + 1 for c in eq.consumption)
        or any(len(t) != len(M[0]) for t in eq.theta)
    ):
        raise ValueError("equilibrium shapes do not match the agents and the payoff matrix")

    def total(values: Sequence[Number]) -> Number:
        if _is_exact(*values):
            return sum(values, Fraction(0))
        return math.fsum(float(v) for v in values)

    def dot(xs: Sequence[Number], ys: Sequence[Number]) -> Number:
        if _is_exact(*xs, *ys):
            return sum((x * y for x, y in zip(xs, ys, strict=True)), Fraction(0))
        return math.fsum(float(x) * float(y) for x, y in zip(xs, ys, strict=True))

    clears_today = _close(total([c[0] for c in eq.consumption]), total([a.c0 for a in ags]), tol)
    clears_states = all(
        _close(total([c[1 + w] for c in eq.consumption]), total([a.endowment[w] for a in ags]), tol)
        for w in range(n)
    )
    equal_mrs = True
    for a, c in zip(ags, eq.consumption, strict=True):
        try:
            implied = mrs_implied_psi(a, c, beta=b)
        except ValueError:
            equal_mrs = False
            break
        if not all(_close(x, y, tol) for x, y in zip(implied, eq.psi, strict=True)):
            equal_mrs = False
    net_trade_zero = all(
        _close(total([t[j] for t in eq.theta]), Fraction(0), tol) for j in range(len(M[0]))
    )
    budgets_hold = all(
        _close(w, total([a.c0, dot(eq.psi, a.endowment)]), tol)
        and _close(total([c[0], dot(eq.psi, c[1:])]), w, tol)
        for a, c, w in zip(ags, eq.consumption, eq.wealth, strict=True)
    )
    trades_match = all(
        _close(dot(M[w], t), total([c[1 + w], -a.endowment[w]]), tol)
        for a, c, t in zip(ags, eq.consumption, eq.theta, strict=True)
        for w in range(n)
    )
    ok = (
        clears_today
        and clears_states
        and equal_mrs
        and net_trade_zero
        and budgets_hold
        and trades_match
    )
    return VerificationReport(
        clears_today, clears_states, equal_mrs, net_trade_zero, budgets_hold, trades_match, ok
    )


# ------------------------------------------------------------------------------------- Pareto checks
def welfare_weights(agents: Sequence[Agent], eq: Equilibrium) -> tuple[Number, ...]:
    """Planner weights ``1 / lambda*_m`` with ``lambda*_m = u'(c0_m) = c0_m^(-g)``, i.e. ``c0_m^g``.

    With these weights the planner's optimum is the equilibrium allocation (Theorem 5.3). Exact for
    log utility (``g = 1``: the weight is ``c0_m``).
    """
    if len(agents) != len(eq.consumption):
        raise ValueError("one consumption plan per agent is required")
    return tuple(_power(c[0], a.gamma) for a, c in zip(agents, eq.consumption, strict=True))


def _planner_good(
    coeffs: list[float], gammas: list[float], supply: float
) -> tuple[list[float], float]:
    """Maximise ``sum_m coeffs_m u_m(c_m)`` subject to ``sum_m c_m = supply`` (one good).

    KKT: ``coeffs_m c_m^(-g_m) = mu``, so ``c_m = (coeffs_m / mu)^(1/g_m)``; total demand is strictly
    decreasing in ``mu``, and ``L = log mu`` is found by ``brentq`` on a bracket where demand is
    ``>= supply`` (low end) and ``<= supply`` (high end). Returns the allocation and ``mu``.
    """
    k = len(coeffs)
    logs = [math.log(c) for c in coeffs]

    def excess(L: float) -> float:
        return (
            math.fsum(math.exp((lc - L) / g) for lc, g in zip(logs, gammas, strict=True)) - supply
        )

    low = min(lc - g * math.log(supply) for lc, g in zip(logs, gammas, strict=True))
    high = max(lc - g * math.log(supply / k) for lc, g in zip(logs, gammas, strict=True))
    L = float(brentq(excess, low, high, xtol=PLANNER_XTOL, rtol=4 * np.finfo(float).eps))
    return [math.exp((lc - L) / g) for lc, g in zip(logs, gammas, strict=True)], math.exp(L)


def _planner(
    agents: Sequence[Agent], weights: Sequence[Number], beta: object
) -> tuple[list[list[float]], list[float]]:
    """Weighted-welfare optimum. The objective ``sum_m weights_m U_m`` is separable across goods
    (today and each state), so each good is an independent one-dimensional problem."""
    ags = list(agents)
    if len(weights) != len(ags) or any(float(x) <= 0 for x in weights):
        raise ValueError("one strictly positive weight per agent is required")
    b = float(to_fraction(beta))
    if b <= 0:
        raise ValueError("beta must be strictly positive")
    n = len(ags[0].beliefs)
    gammas = [float(a.gamma) for a in ags]
    alloc = [[0.0] * (n + 1) for _ in ags]
    multipliers: list[float] = []
    for good in range(n + 1):
        if good == 0:
            coeffs = [float(wt) for wt in weights]
            supply = float(sum((a.c0 for a in ags), Fraction(0)))
        else:
            coeffs = [
                float(wt) * b * float(a.beliefs[good - 1])
                for wt, a in zip(weights, ags, strict=True)
            ]
            supply = float(sum((a.endowment[good - 1] for a in ags), Fraction(0)))
        if supply <= 0:
            raise ValueError(f"aggregate supply of good {good} is zero")
        shares, mu = _planner_good(coeffs, gammas, supply)
        for m, x in enumerate(shares):
            alloc[m][good] = x
        multipliers.append(mu)
    return alloc, multipliers


def welfare_optimum(
    agents: Sequence[Agent],
    weights: Sequence[Number],
    beta: object = 1,
    start: Sequence[Sequence[float]] | None = None,
) -> tuple[tuple[float, ...], ...]:
    """Allocation maximising ``sum_m weights_m U_m`` subject to aggregate resources (numerical).

    Solved through the planner's first-order conditions good by good (see ``_planner_good``); the
    problem is strictly concave and the method is globally convergent, so the result does not depend
    on ``start``. ``start`` (a feasible allocation, per agent ``(c0, c_1..c_Omega)``) is accepted for
    the interface and validated for shape and positivity only.

    Returns:
        Per agent ``(c0, c_1, ..., c_Omega)`` as floats.

    Raises:
        ValueError: invalid weights, beta, start, or zero aggregate supply of a good.
    """
    if start is not None:
        n = len(agents[0].beliefs) if agents else 0
        if len(start) != len(agents) or any(
            len(r) != n + 1 or any(x <= 0 for x in r) for r in start
        ):
            raise ValueError("start must give a strictly positive (c0, c_1..c_Omega) per agent")
    alloc, _ = _planner(agents, weights, beta)
    return tuple(tuple(r) for r in alloc)


def representative_agent_psi(
    agents: Sequence[Agent], eq: Equilibrium, beta: object = 1
) -> tuple[float, ...]:
    """State prices of the representative agent with the equilibrium welfare weights (numerical).

    The planner's multiplier on good ``t`` is the representative agent's marginal utility of
    aggregate consumption of that good (prices are not used). Hence
    ``psi_omega = mu_omega / mu_0``; it reproduces ``eq.psi`` in a complete market (Theorem 5.3).
    """
    _, multipliers = _planner(agents, welfare_weights(agents, eq), beta)
    return tuple(mu / multipliers[0] for mu in multipliers[1:])


# ------------------------------------------------------------------------------------- scoring
def _validate_scoring_parameters(gamma: object, beta: object) -> tuple[Fraction, Fraction]:
    g = to_fraction(gamma)
    b = to_fraction(beta)
    if g <= 0:
        raise ValueError(f"gamma must be strictly positive, got {g}")
    if b <= 0:
        raise ValueError(f"beta must be strictly positive, got {b}")
    return g, b


def _consumption(c: object, what: str) -> Fraction:
    value = to_fraction(c)
    if value < 0:
        raise ValueError(f"negative consumption: {what} = {value}")
    return value


def crra_utility(c: object, gamma: object) -> float:
    """CRRA utility ``u(c) = c^(1-g) / (1-g)``, and ``u(c) = ln c`` when ``g = 1``.

    This is the form in ``docs/game-rules.md`` section 2.1 (no additive constant), so that
    :func:`certainty_equivalent` inverts it exactly.

    Args:
        c: consumption, ``>= 0`` (int, Fraction, str or float; read exactly).
        gamma: relative risk aversion ``g > 0``.

    Returns:
        ``u(c)`` as a float; ``-inf`` at ``c = 0`` when ``g >= 1`` (``ln 0`` and ``0^(negative)``),
        ``0.0`` at ``c = 0`` when ``g < 1``.

    Raises:
        ValueError: ``c < 0`` or ``g <= 0``.
    """
    value = _consumption(c, "c")
    g = to_fraction(gamma)
    if g <= 0:
        raise ValueError(f"gamma must be strictly positive, got {g}")
    if value == 0:
        return -math.inf if g >= 1 else 0.0
    if g == 1:
        return math.log(value)  # value is converted to float by math.log
    exponent = 1 - g
    return math.pow(float(value), float(exponent)) / float(exponent)


def _weighted_ce(
    consumption: Sequence[Fraction], weights: Sequence[Fraction], g: Fraction
) -> float:
    """Certainty equivalent of a plan under normalised weights ``w`` (``sum w = 1``).

    Solves ``u(CE) = sum_k w_k u(c_k)`` for CRRA ``u``, which is the weighted power mean

        CE = exp(sum_k w_k ln c_k)                          if g = 1,
        CE = (sum_k w_k c_k^(1-g))^(1/(1-g))                otherwise,

    algebraically identical to ``((1-g) * sum_k w_k u(c_k))^(1/(1-g))`` but without dividing by
    ``1 - g``. If ``g >= 1`` and some ``c_k = 0`` with ``w_k > 0``, the expected utility is ``-inf``
    and ``CE = 0`` exactly (``docs/game-rules.md`` section 6).
    """
    if g >= 1 and any(c == 0 for c, w in zip(consumption, weights, strict=True) if w > 0):
        return 0.0
    if g == 1:
        return math.exp(
            math.fsum(float(w) * math.log(c) for c, w in zip(consumption, weights, strict=True))
        )
    exponent = float(1 - g)
    mean = math.fsum(
        float(w) * math.pow(float(c), exponent) for c, w in zip(consumption, weights, strict=True)
    )
    return math.pow(mean, 1.0 / exponent)


def certainty_equivalent(c0: object, c_state: object, gamma: object, beta: object) -> float:
    """Realised certainty equivalent of a plan in the drawn state (round scoring, ADR-013).

    With ``y = (u(c0) + beta * u(c_state)) / (1 + beta)`` (``docs/game-rules.md`` section 6):
    ``CE = exp(y)`` if ``g = 1``, else ``CE = ((1-g) * y)^(1/(1-g))``; ``CE = 0`` when ``y = -inf``.
    ``CE`` is the sure consumption, in c0 units, that gives the same utility. The round score is
    ``CE(final plan) - CE(endowment-only plan) + bonus - penalties`` (computed by the caller).

    Args:
        c0: consumption today, ``e0 - s . theta`` (``>= 0``); pass consumption, not the trade cost.
        c_state: consumption in the drawn state, ``e_omega + (D theta)_omega`` (``>= 0``).
        gamma: relative risk aversion ``g > 0``.
        beta: time-preference factor ``> 0`` (0.96 in play, ``docs/game-rules.md`` section 2.3).

    Returns:
        ``CE >= 0`` as a float. Constant consumption ``c`` gives ``CE = c`` up to rounding.

    Raises:
        ValueError: negative consumption (names the argument), ``g <= 0`` or ``beta <= 0``.
    """
    g, b = _validate_scoring_parameters(gamma, beta)
    plan = (_consumption(c0, "c0"), _consumption(c_state, "c_state"))
    return _weighted_ce(plan, (1 / (1 + b), b / (1 + b)), g)


def expected_certainty_equivalent(
    c0: object, c_states: Sequence[object], beliefs: Sequence[object], gamma: object, beta: object
) -> float:
    """Expected-utility certainty equivalent of a plan (debrief diagnostic, ``game-rules.md`` 6).

    With ``U = u(c0) + beta * sum_omega p_omega u(c_omega)`` (book p. 80), ``CE`` solves
    ``(1 + beta) u(CE) = U``, i.e. ``y = U / (1 + beta)`` and the same inversion as
    :func:`certainty_equivalent`. ``CE = 0`` when ``U = -inf`` (zero consumption in a state with
    positive probability and ``g >= 1``). Pass the player's beliefs or the true ``p`` to separate
    luck from skill.

    Args:
        c0: consumption today (``>= 0``).
        c_states: consumption per state (each ``>= 0``), length ``Omega``.
        beliefs: probabilities, length ``Omega``; strictly positive and summing to exactly 1.
        gamma: relative risk aversion ``g > 0``.
        beta: time-preference factor ``> 0``.

    Raises:
        ValueError / TypeError: negative consumption (names the state), length mismatch, beliefs
            not a strictly positive probability vector, ``g <= 0`` or ``beta <= 0``.
    """
    g, b = _validate_scoring_parameters(gamma, beta)
    p = to_vector(beliefs)
    states = to_vector(c_states)
    if len(states) != len(p):
        raise ValueError(f"c_states has {len(states)} entries but beliefs have {len(p)}")
    if any(x <= 0 for x in p):
        raise ValueError(f"beliefs must be strictly positive, got {p}")
    if sum(p, Fraction(0)) != 1:
        raise ValueError(f"beliefs sum to {sum(p, Fraction(0))}, not exactly 1")
    plan = (_consumption(c0, "c0"),) + tuple(
        _consumption(c, f"state {k + 1}") for k, c in enumerate(states)
    )
    weights = (1 / (1 + b),) + tuple(b * x / (1 + b) for x in p)
    return _weighted_ce(plan, weights, g)
