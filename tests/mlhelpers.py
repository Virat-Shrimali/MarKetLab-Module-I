"""Independent oracles and Hypothesis strategies for the MarketLab tests.

Nothing here imports marketlab_core: these helpers are the *independent check* (SymPy and
plain Fraction arithmetic), so a bug in the implementation cannot hide in the oracle.
"""
from __future__ import annotations

import itertools
import json
from fractions import Fraction
from pathlib import Path

import sympy
from hypothesis import strategies as st

F = Fraction
FIXTURE_PATH = Path(__file__).parent / "fixtures" / "book_examples.json"


def load_book() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


# ---------- exact conversions ----------
def fvec(values) -> tuple[Fraction, ...]:
    return tuple(Fraction(v) for v in values)


def fmat(rows) -> tuple[tuple[Fraction, ...], ...]:
    return tuple(fvec(r) for r in rows)


def col(D, j):
    return tuple(row[j] for row in D)


def cols(D, idx):
    return tuple(tuple(row[j] for j in idx) for row in D)


# ---------- exact linear algebra oracles (SymPy) ----------
def sym(D) -> sympy.Matrix:
    return sympy.Matrix([[sympy.Rational(x.numerator, x.denominator) for x in row] for row in D])


def sym_rank(D) -> int:
    return sym(D).rank()


def sym_inverse(D) -> tuple[tuple[Fraction, ...], ...]:
    inv = sym(D).inv()
    return tuple(
        tuple(Fraction(int(inv[i, j].p), int(inv[i, j].q)) for j in range(inv.cols))
        for i in range(inv.rows)
    )


# ---------- plain Fraction arithmetic ----------
def row_times(psi, D) -> tuple[Fraction, ...]:
    """<psi|D : one entry per security."""
    return tuple(sum(psi[w] * D[w][n] for w in range(len(D))) for n in range(len(D[0])))


def times_col(D, theta) -> tuple[Fraction, ...]:
    """D|theta> : one entry per state."""
    return tuple(sum(row[n] * theta[n] for n in range(len(theta))) for row in D)


def dot(a, b) -> Fraction:
    return sum((x * y for x, y in zip(a, b, strict=True)), Fraction(0))


# ---------- Hypothesis strategies (all exact rationals) ----------
def positive_fractions(n: int):
    """n strictly positive rationals with denominator 10 (0.1 .. 0.9)."""
    return st.lists(st.integers(1, 9).map(lambda a: Fraction(a, 10)), min_size=n, max_size=n)


def probability_vectors(n: int):
    """n strictly positive rationals summing to exactly 1."""
    return st.lists(st.integers(1, 9), min_size=n, max_size=n).map(
        lambda w: tuple(Fraction(x, sum(w)) for x in w)
    )


def int_matrices(rows: int, cols_: int, lo: int = -2, hi: int = 4):
    return st.lists(
        st.lists(st.integers(lo, hi).map(Fraction), min_size=cols_, max_size=cols_),
        min_size=rows,
        max_size=rows,
    ).map(lambda m: tuple(tuple(r) for r in m))


@st.composite
def dominant_square(draw, n: int):
    """Strictly diagonally dominant integer matrix (10*I + A, A in 0..3): always invertible."""
    A = draw(int_matrices(n, n, 0, 3))
    return tuple(
        tuple(A[i][j] + (10 if i == j else 0) for j in range(n)) for i in range(n)
    )


@st.composite
def full_row_rank_markets(draw, max_extra: int = 2):
    """(D, psi, s): Omega states, N >= Omega securities, rank D = Omega, s = psi D, psi >> 0.

    Extra columns are generic integer columns; rank Omega is guaranteed by the dominant
    square block. Prices are consistent by construction, so the market is arbitrage-free.
    """
    omega = draw(st.integers(2, 3))
    extra = draw(st.integers(0, max_extra))
    base = draw(dominant_square(omega))
    extra_cols = draw(int_matrices(omega, extra, 0, 4)) if extra else tuple(() for _ in range(omega))
    D = tuple(tuple(base[i]) + tuple(extra_cols[i]) for i in range(omega))
    psi = tuple(draw(positive_fractions(omega)))
    return D, psi, row_times(psi, D)


def all_bases(D):
    """Every set of Omega columns whose submatrix is invertible (SymPy rank check)."""
    omega, n = len(D), len(D[0])
    return [b for b in itertools.combinations(range(n), omega) if sym_rank(cols(D, b)) == omega]
