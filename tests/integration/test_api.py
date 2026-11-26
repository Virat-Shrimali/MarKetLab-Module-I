"""HTTP and WebSocket layer (server/main.py). The web layer only translates messages
finance is tested elsewhere.

Endpoints (build doc 8, first cut) + ONE addition the tests need: POST /games/{id}/host/advance, because the
server owns the clock (build doc 8.1) and a test cannot wait for twelve real timers. It also gives the host
console its 'start / next' control.

    POST /games                         {"seed", "players":[{"name","type"}], "hint_level"?, "schedule"?}  -> 201 {"id","players":[{"id","name","type"}]}
    POST /games/{id}/host/advance       lobby -> trading (opens next round) | trading -> settled (close, draw, settle) | settled -> trading | game_over
                                        -> 200 {"phase", "round"}
    GET  /games/{id}/round?player_id=   -> 200 {"index","phase","market","assets","states","D","quotes":{"mid","bid","ask"},
                                                 "endowment":{"c0","states"}, "implied_psi"? }   (409 if no round is open)
    POST /games/{id}/trade              {"player_id","theta"} -> 200 {"accepted","reason"}
    POST /games/{id}/arbitrage-claim    {"player_id","theta"} -> 200 {"valid","winner","bonus","penalty","reason","failed_conditions"}
    GET  /games/{id}/log                -> 200 {"seed","events":[...]}
    WS   /games/{id}/live?player_id=    JSON messages {"type": ...} using the build-doc names
    All numbers on the wire are exact fraction strings ("24/25")
    the UI rounds to 3 decimals.
    Errors: 4xx with {"detail": "<plain-language string>"}.
"""
from __future__ import annotations

from fractions import Fraction

import pytest
from starlette.websockets import WebSocketDisconnect

from conftest import (PLAYERS, W6_QUOTES, W6_ROUND, W6_THETA, advance, claim, create_game, get_round,
                         parse_round, trade)

pytestmark = pytest.mark.integration


def w6_game(client, **extra):
    gid, pids = create_game(client, seed=1, schedule=[W6_ROUND], **extra)
    advance(client, gid)                                    # open round 1
    return gid, pids


class TestGameLifecycle:
    def test_create_game_returns_ids_but_no_private_data(self, client):
        r = client.post("/games", json={"seed": 7, "players": PLAYERS})
        assert r.status_code == 201
        body = r.json()
        assert body["id"] and [p["name"] for p in body["players"]] == ["Priya", "Sam"]
        assert "beliefs" not in r.text.lower()                              # beliefs are private

    @pytest.mark.parametrize("payload", [
        {"seed": 7, "players": []},
        {"seed": "abc", "players": PLAYERS},
        {"seed": 7, "players": [{"name": "X", "type": "wizard"}]},
        {"players": PLAYERS},
    ])
    def test_invalid_game_requests_get_plain_language_errors(self, client, payload):
        r = client.post("/games", json=payload)
        assert r.status_code in (400, 422)
        assert isinstance(r.json()["detail"], str) and r.json()["detail"]

    def test_unknown_game_is_404_with_a_readable_message(self, client):
        r = client.get("/games/nope/round", params={"player_id": "x"})
        assert r.status_code == 404 and isinstance(r.json()["detail"], str)

    def test_round_is_not_available_before_the_host_starts_it(self, client):
        gid, (pid, _) = create_game(client)
        r = client.get(f"/games/{gid}/round", params={"player_id": pid})
        assert r.status_code == 409 and isinstance(r.json()["detail"], str)

    def test_host_advance_walks_trading_settled_next_round(self, client):
        gid, _ = create_game(client)
        assert advance(client, gid) == {"phase": "trading", "round": 1}
        assert advance(client, gid) == {"phase": "settled", "round": 1}
        assert advance(client, gid) == {"phase": "trading", "round": 2}


class TestRoundPayload:
    def test_exact_payoff_table_and_quotes(self, client, eco):
        gid, (pid, _) = create_game(client, schedule=[{**W6_ROUND, "quote_override": None}])
        advance(client, gid)
        rnd = get_round(client, gid, pid)
        D, s = parse_round(rnd)
        assert rnd["index"] == 1 and rnd["assets"] == ["Bond", "A", "B", "C"]
        assert D == [list(r) for r in eco["D"]] and s == eco["s"]           # exact fractions, not rounded floats

    def test_defects_are_never_flagged_to_players(self, client):
        gid, (pid, _) = w6_game(client)
        assert "defect" not in client.get(f"/games/{gid}/round", params={"player_id": pid}).text.lower()

    def test_other_players_data_is_not_leaked(self, client):
        gid, (a, b) = w6_game(client)
        trade(client, gid, b, (0, 0, 0, 0))
        assert b not in client.get(f"/games/{gid}/round", params={"player_id": a}).text

    def test_hint_levels_control_when_implied_state_prices_appear(self, client):
        gid, (pid, _) = w6_game(client, hint_level="practice")
        assert "implied_psi" in get_round(client, gid, pid)                 # practice: shown from the start
        gid2, (pid2, _) = w6_game(client, hint_level="standard")
        assert "implied_psi" not in get_round(client, gid2, pid2)           # standard: hidden until the verdict

    def test_unknown_player_is_rejected(self, client):
        gid, _ = w6_game(client)
        assert client.get(f"/games/{gid}/round", params={"player_id": "ghost"}).status_code in (403, 404)


class TestTradeAndClaim:
    def test_w6_arbitrage_through_the_api(self, client):
        gid, (a, b) = w6_game(client)
        r = claim(client, gid, a, W6_THETA)
        assert r.status_code == 200
        body = r.json()
        assert body["valid"] is True and body["winner"] is True and Fraction(body["bonus"]) > 0
        late = claim(client, gid, b, W6_THETA).json()
        assert late["valid"] is True and late["winner"] is False and Fraction(late["bonus"]) == 0

    def test_rejection_names_the_failed_condition(self, client):
        gid, (a, _) = w6_game(client)
        body = claim(client, gid, a, (1, 0, 0, 0)).json()
        assert body["valid"] is False and "cost" in body["failed_conditions"]
        assert "costs" in body["reason"] and Fraction(body["penalty"]) > 0

    def test_client_cannot_influence_the_verdict(self, client):
        """The server is the authority: extra fields claiming a cost or a verdict are ignored (or refused)."""
        gid, (a, _) = w6_game(client)
        r = client.post(f"/games/{gid}/arbitrage-claim",
                        json={"player_id": a, "theta": ["1", "0", "0", "0"], "cost": "-100", "valid": True, "bonus": "999"})
        assert r.status_code in (200, 422)
        if r.status_code == 200:
            assert r.json()["valid"] is False and Fraction(r.json()["bonus"]) == 0

    @pytest.mark.parametrize("theta", [["abc", "0", "0", "0"], ["1", "2"], [], None, ["NaN", "0", "0", "0"]])
    def test_malformed_input_gets_a_plain_language_error(self, client, theta):
        gid, (a, _) = w6_game(client)
        for path in ("trade", "arbitrage-claim"):
            r = client.post(f"/games/{gid}/{path}", json={"player_id": a, "theta": theta})
            assert r.status_code in (400, 422)
            detail = r.json()["detail"]
            assert isinstance(detail, str) and detail and "Traceback" not in detail

    def test_trade_budget_rejection_is_a_normal_response_not_an_error(self, client):
        gid, (a, _) = w6_game(client)
        ok = trade(client, gid, a, (1, 0, 0, 0)).json()
        big = trade(client, gid, a, (100, 0, 0, 0)).json()
        assert ok["accepted"] is True
        assert big["accepted"] is False and "budget" in big["reason"].lower()

    def test_actions_after_the_window_closes_are_refused(self, client):
        gid, (a, _) = w6_game(client)
        advance(client, gid)                                                # trading -> settled
        r = claim(client, gid, a, W6_THETA)
        assert r.status_code in (200, 409)
        if r.status_code == 200:
            assert r.json()["valid"] is False and "closed" in r.json()["reason"].lower()


class TestLogExport:
    def test_log_has_seed_and_events_and_is_exact(self, client):
        gid, (a, _) = w6_game(client)
        claim(client, gid, a, W6_THETA)
        advance(client, gid)
        log = client.get(f"/games/{gid}/log").json()
        assert log["seed"] == 1
        types = [e["type"] for e in log["events"]]
        for needed in ("round_started", "quotes_posted", "claim_result", "state_revealed", "scores"):
            assert needed in types
        quotes = next(e for e in log["events"] if e["type"] == "quotes_posted")
        assert [str(Fraction(x)) for x in quotes["mid"]] == W6_QUOTES        # stored as exact fraction strings


class TestWebSocket:
    def test_connect_receives_round_started_and_quotes_posted(self, client):
        gid, (a, _) = w6_game(client)
        with client.websocket_connect(f"/games/{gid}/live?player_id={a}") as ws:
            seen = {ws.receive_json()["type"], ws.receive_json()["type"]}
        assert seen == {"round_started", "quotes_posted"}

    def test_winning_claim_is_broadcast_to_the_other_player(self, client):
        gid, (a, b) = w6_game(client)
        with client.websocket_connect(f"/games/{gid}/live?player_id={b}") as ws_b:
            ws_b.receive_json()
            ws_b.receive_json()   # round_started, quotes_posted
            assert claim(client, gid, a, W6_THETA).json()["winner"] is True
            msg = ws_b.receive_json()
            assert msg["type"] == "claim_result"
            assert msg["winner"] == a or msg.get("winner_id") == a

    def test_bad_player_id_is_refused_on_connect(self, client):
        gid, _ = w6_game(client)
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f"/games/{gid}/live?player_id=ghost") as ws:
                ws.receive_json()
