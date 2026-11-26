"""Shared fixtures. Golden numbers come from tests/fixtures/book_examples.json (the project's golden file,
read-only for tests)(its `book_problem_5_4` key holds book Problem 5.4).

Rules for everyone (human or AI) editing this repo:
  * Tests are the spec. An implementation change never edits a test to make it pass.
  * Exact arithmetic for anything that decides a bonus or a golden value (Fraction).
  * Floats only where the code under test is numerical by nature (LP, root finding), and
    then with an explicit tolerance stated in the test.
"""
from __future__ import annotations

import json
import os
from fractions import Fraction
from pathlib import Path

import pytest
from hypothesis import HealthCheck, assume, settings
from hypothesis import strategies as st

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "book_examples.json"

# Hypothesis: exact Fractions and LPs are slow, so no per-example deadline.
settings.register_profile("dev", max_examples=40, deadline=None,
                          suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much])
settings.register_profile("ci", max_examples=200, deadline=None, derandomize=True,
                          suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much])
settings.load_profile(os.getenv("HYPOTHESIS_PROFILE", "dev"))


def fr(x):
    """Recursively turn fraction strings in fixture data into Fractions."""
    if isinstance(x, str):
        return Fraction(x)
    if isinstance(x, (list, tuple)):
        return [fr(i) for i in x]
    return x


def fvec(*xs):
    return tuple(Fraction(x) for x in xs)


def _e(i, n=4):
    return ["1" if k == i else "0" for k in range(n)]


def adapt_book(raw: dict) -> dict:
    """Map the project's golden file (tests/fixtures/book_examples.json, never edited by the tests) onto the
    names the tests use. The numbers are untouched; only keys are renamed or derived from other keys."""
    w3, w2, w4, w5, w6, w7, w8 = (raw[k] for k in ("W3", "W2", "W4", "W5", "W6", "W7", "W8"))
    book = {k: dict(v) for k, v in raw.items() if k.startswith("W")}
    book["economy"] = {k: w3[k] for k in ("states", "assets", "D", "psi", "p", "s", "r", "q")} | {"sdf": w3["M"]}
    book["W2"].update(columns_a=[0, 1], theta_a=w2["theta_basis_12"], columns_b=[1, 2], theta_b=w2["theta_basis_23"])
    book["W4"].update(d=_e(3))
    book["W5"].update(incomplete_open_interval=w5["incomplete_range"])
    book["W6"].update(quotes=w6["s_bad"], cost_under_correct_quotes=w6["cost_at_fair_quotes"])
    book["W7"].update(d=_e(3), open_interval=w7["interval"], unhedgeable_direction=w7["n"],
                      attainable_example=_e(0), attainable_example_price=w3["psi"][0])
    book["W8"] = dict(w8) | {
        "beta": "1",
        "agents": [{"beliefs": a["beliefs"], "c0": a["endowment"][0], "endowment": a["endowment"][1:]} for a in w8["agents"]],
        "consumption": [w8["c1"], w8["c2"]], "theta": [w8["theta1"], w8["theta2"]],
        "welfare_weights": w8["weights"],
        "representative_agent_psi": w8["psi"],       # the weighted-welfare agent reproduces psi (Thm 5.3 / eq. 5.37-5.43)
    }
    return book


@pytest.fixture(scope="session")
def book():
    with open(FIXTURE_PATH, encoding="utf-8") as fh:
        raw = json.load(fh)
    book = adapt_book(raw)
    book["book_problem_5_4"] = raw["book_problem_5_4"]
    return book


@pytest.fixture(scope="session")
def eco(book):
    """The MarketLab economy (build doc sec.3) as raw Fractions."""
    e = book["economy"]
    return {
        "states": tuple(e["states"]),
        "assets": tuple(e["assets"]),
        "D": fr(e["D"]),
        "psi": tuple(fr(e["psi"])),
        "p": tuple(fr(e["p"])),
        "s": tuple(fr(e["s"])),
        "q": tuple(fr(e["q"])),
        "sdf": tuple(fr(e["sdf"])),
        "r": Fraction(e["r"]),
    }


@pytest.fixture(scope="session")
def eco_config(book):
    """Economy as a JSON-style config dict, the way a game config file would hold it.

    Decimals are given as *strings* (the safe form) except `psi_float_style`, which is used to
    prove the loader does not do Fraction(0.988)-style float conversion.
    """
    e = book["economy"]
    dec = lambda x: str(float(Fraction(x)))  # noqa: E731  e.g. "0.988"
    return {
        "states": list(e["states"]),
        "assets": list(e["assets"]),
        "p": [dec(x) for x in e["p"]],
        "psi": [dec(x) for x in e["psi"]],
        "D": [[dec(x) for x in row] for row in e["D"]],
    }


# ----------------------------------------------------------------------------- server-side helpers
@pytest.fixture()
def economy_obj(eco_config):
    """The W3 economy as a marketlab_core Economy object (integration tests only)."""
    import marketlab_core.economy as economy_mod
    return economy_mod.load_economy(eco_config)


@pytest.fixture()
def make_client():
    """Factory for a FastAPI TestClient. Imports lazily so a missing server fails per-test, not at collection."""
    def _make():
        from fastapi.testclient import TestClient
        from server.main import app
        return TestClient(app)
    return _make


@pytest.fixture()
def client(make_client):
    return make_client()


# ============================================================================= Hypothesis strategies
# Everything is small and rational so results can be asserted exactly. Each strategy states the mathematical
# precondition it guarantees; a property test may rely on nothing else.
small_int = st.integers(min_value=-5, max_value=5)
pos_int = st.integers(min_value=1, max_value=6)


@st.composite
def pos_fraction(draw, max_num=12, max_den=8):
    """Strictly positive rational."""
    return Fraction(draw(st.integers(1, max_num)), draw(st.integers(1, max_den)))


@st.composite
def any_fraction(draw, max_num=12, max_den=8):
    return Fraction(draw(st.integers(-max_num, max_num)), draw(st.integers(1, max_den)))


def vector(elem, n):
    return st.lists(elem, min_size=n, max_size=n).map(tuple)


def int_matrix(rows, cols, lo=-4, hi=4):
    return st.lists(st.lists(st.integers(lo, hi), min_size=cols, max_size=cols),
                    min_size=rows, max_size=rows)


def det(M):
    """Exact determinant of a small square matrix (Fractions), fraction-free Laplace/Bareiss."""
    A = [[Fraction(x) for x in r] for r in M]
    n = len(A)
    sign, d = 1, Fraction(1)
    for i in range(n):
        piv = next((k for k in range(i, n) if A[k][i] != 0), None)
        if piv is None:
            return Fraction(0)
        if piv != i:
            A[i], A[piv] = A[piv], A[i]
            sign = -sign
        d *= A[i][i]
        for k in range(i + 1, n):
            f = A[k][i] / A[i][i]
            for c in range(i, n):
                A[k][c] -= f * A[i][c]
    return sign * d


@st.composite
def invertible_matrix(draw, n):
    """Square integer matrix with det != 0 (so rank = n: a complete market, unique psi)."""
    M = draw(int_matrix(n, n))
    assume(det(M) != 0)
    return M


@st.composite
def rank_deficient_3x2(draw):
    """3 states, 2 assets, third row = row1 + row2: rank 2 < 3 states (incomplete market).

    Left null vector is n = (1, 1, -1): a payoff d is attainable iff d1 + d2 - d3 == 0.
    Guarantees rank == 2 (columns not parallel).
    """
    r1 = draw(vector(st.integers(0, 4), 2))
    r2 = draw(vector(st.integers(0, 4), 2))
    D = [list(r1), list(r2), [a + b for a, b in zip(r1, r2)]]
    assume(r1[0] * r2[1] - r1[1] * r2[0] != 0)
    return D


@st.composite
def wide_2x3(draw):
    """2 states, 3 securities with rank 2 (complete; one redundant security)."""
    M = draw(int_matrix(2, 3))
    minors = [M[0][i] * M[1][j] - M[0][j] * M[1][i] for i, j in [(0, 1), (0, 2), (1, 2)]]
    assume(any(m != 0 for m in minors))
    return M


def positive_state_prices(n):
    """psi >> 0 (strictly positive), the precondition of the fundamental theorem's 'no arbitrage'."""
    return vector(pos_fraction(), n)


def price_row(D, psi):
    """s = psi D computed exactly (the no-arbitrage price row for a given psi)."""
    return tuple(sum(psi[w] * D[w][n] for w in range(len(D))) for n in range(len(D[0])))


@st.composite
def probability_vector(draw, n):
    """Strictly positive rational probabilities summing to 1."""
    w = draw(vector(st.integers(1, 9), n))
    tot = sum(w)
    return tuple(Fraction(x, tot) for x in w)


@st.composite
def log_agents(draw, n_states, n_agents=2):
    """Inputs for the closed-form log-utility equilibrium.

    Guarantees (needed for the equilibrium to exist and ψ>>0):
      * every agent has c0 endowment >= 1, so wealth is strictly positive at all prices
      * aggregate endowment is strictly positive in every state (build doc / W8 edge case)
      * beliefs strictly positive
    Individual agents may hold zero endowment in a state (W8 itself does).
    """
    agents = []
    for _ in range(n_agents):
        agents.append({
            "beliefs": draw(probability_vector(n_states)),
            "c0": Fraction(draw(st.integers(1, 4))),
            "endowment": tuple(Fraction(x) for x in draw(vector(st.integers(0, 4), n_states))),
        })
    for w in range(n_states):
        assume(sum(a["endowment"][w] for a in agents) > 0)
    return agents


# ============================================================================= HTTP helpers (API + e2e tests)
# The same calls a headless Module 5 agent would make.
W6_QUOTES = ["24/25", "19/20", "99/100", "49/50"]          # (0.96, 0.95, 0.99, 0.98): book W6 / Priya's round
W6_THETA = ["-39", "10", "30", "-2"]
W6_ROUND = {"index": 1, "market": "real", "assets": ["Bond", "A", "B", "C"], "defect": False,
            "quote_override": W6_QUOTES}
PLAYERS = [{"name": "Priya", "type": "cautious"}, {"name": "Sam", "type": "aggressive"}]


def create_game(client, seed=7, players=None, **extra):
    r = client.post("/games", json={"seed": seed, "players": players or PLAYERS, **extra})
    assert r.status_code == 201, r.text
    body = r.json()
    return body["id"], [p["id"] for p in body["players"]]


def advance(client, gid):
    r = client.post(f"/games/{gid}/host/advance")
    assert r.status_code == 200, r.text
    return r.json()


def get_round(client, gid, pid):
    r = client.get(f"/games/{gid}/round", params={"player_id": pid})
    assert r.status_code == 200, r.text
    return r.json()


def parse_round(rnd):
    """-> (D, mid quotes) as Fractions from the exact-fraction-string payload."""
    D = [[Fraction(x) for x in row] for row in rnd["D"]]
    s = tuple(Fraction(x) for x in rnd["quotes"]["mid"])
    return D, s


def claim(client, gid, pid, theta):
    return client.post(f"/games/{gid}/arbitrage-claim", json={"player_id": pid, "theta": [str(x) for x in theta]})


def trade(client, gid, pid, theta):
    return client.post(f"/games/{gid}/trade", json={"player_id": pid, "theta": [str(x) for x in theta]})
