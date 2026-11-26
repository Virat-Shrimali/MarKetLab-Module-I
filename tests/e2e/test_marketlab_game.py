"""End-to-end: a whole seeded 12-round game driven only through the public HTTP API.

This is exactly what a Module 5 agent does (build doc 4.6: 'agents call the same API and run headless'), so
passing here also means the headless path works. The browser UI check from slice 2 is a separate Playwright
test (placeholder at the bottom) because the frontend does not exist yet.
"""
from __future__ import annotations


import pytest

import marketlab_core.arbitrage as arbitrage
from conftest import advance, claim, create_game, get_round, parse_round, trade

pytestmark = pytest.mark.e2e


def play(client, seed):
    """Priya claims any arbitrage visible in the posted quotes (found with the core finder), Sam copies her.
    Returns (game id, {round: (priya_response, sam_response)}, log)."""
    gid, (priya, sam) = create_game(client, seed=seed)
    claims = {}
    for _ in range(12):
        phase = advance(client, gid)                                       # opens the next round
        assert phase["phase"] == "trading"
        rnd = get_round(client, gid, priya)
        D, mid = parse_round(rnd)
        theta = arbitrage.find_arbitrage(D, mid)
        if theta is not None:
            claims[rnd["index"]] = (claim(client, gid, priya, theta).json(), claim(client, gid, sam, theta).json())
        trade(client, gid, priya, ["0"] * len(mid))
        assert advance(client, gid)["phase"] == "settled"                  # closes window, draws state, scores
    assert advance(client, gid)["phase"] == "game_over"
    return gid, claims, client.get(f"/games/{gid}/log").json()


def test_full_game_bonus_goes_to_the_first_valid_claim_in_exactly_the_planted_rounds(client):
    _, claims, log = play(client, seed=2026)
    assert set(claims) == {3, 6, 10}                                       # build doc 4.2: defects in rounds 3, 6, 10
    for first, second in claims.values():
        assert first["valid"] and first["winner"] and not second["winner"]
    types = [e["type"] for e in log["events"]]
    assert types.count("state_revealed") == 12 and types[-1] == "game_over"


def test_same_seed_replays_identically_through_the_api(make_client):
    _, _, log_a = play(make_client(), seed=42)
    _, _, log_b = play(make_client(), seed=42)
    assert log_a["seed"] == log_b["seed"] == 42
    assert log_a["events"] == log_b["events"]                              # ids/timestamps live outside 'events'


def test_different_seed_gives_a_different_game(make_client):
    _, _, a = play(make_client(), seed=42)
    _, _, b = play(make_client(), seed=43)
    assert a["events"] != b["events"]


def test_quotes_outside_defect_rounds_are_arbitrage_free_under_the_exact_checker(client):
    gid, (priya, _) = create_game(client, seed=5)
    for _ in range(12):
        advance(client, gid)
        rnd = get_round(client, gid, priya)
        D, mid = parse_round(rnd)
        if rnd["index"] not in (3, 6, 10):
            assert arbitrage.is_arbitrage_free(D, mid)
        advance(client, gid)


@pytest.mark.skip(reason="Slice 2 acceptance (build doc 8.4): needs the React frontend. Playwright test to write: open a "
                         "round-6 style page, type -39/10/30/-2 into the trade ticket, expect live cost -0.200 and payoffs "
                         "0, 0, +1, 0, press 'Claim arbitrage', expect the verdict banner and the negative implied state price marked.")
def test_ui_find_the_w6_arbitrage_by_hand():
    raise AssertionError("write when the frontend exists")
