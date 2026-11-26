"""Agent-written tests for server/main.py beyond tests/integration/test_api.py and tests/e2e.

Each test builds its own app with ``create_app()`` (fresh in-memory store). Covers: the reported
phase after the last round, hint levels after settlement, private round views, random API ids
with the log id mapping, live messages (scores, game over, rejection only to the claimant), and
plain-language errors.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from server.main import create_app

PLAYERS = [{"name": "Priya", "type": "cautious"}, {"name": "Sam", "type": "aggressive"}]
W6_QUOTES = ["24/25", "19/20", "99/100", "49/50"]
W6_THETA = ["-39", "10", "30", "-2"]
W6_ROUND = {
    "index": 1,
    "market": "real",
    "assets": ["Bond", "A", "B", "C"],
    "defect": False,
    "quote_override": W6_QUOTES,
}
INCOMPLETE_ROUND = {
    "index": 1,
    "market": "incomplete",
    "assets": ["Bond", "A", "B"],
    "defect": False,
}


def new_client() -> TestClient:
    return TestClient(create_app())


def create(client: TestClient, **extra: Any) -> tuple[str, list[str]]:
    r = client.post("/games", json={"seed": 1, "players": PLAYERS, **extra})
    assert r.status_code == 201, r.text
    body = r.json()
    return body["id"], [p["id"] for p in body["players"]]


def advance(client: TestClient, gid: str) -> dict[str, Any]:
    r = client.post(f"/games/{gid}/host/advance")
    assert r.status_code == 200, r.text
    result: dict[str, Any] = r.json()
    return result


def test_last_round_reports_settled_then_game_over_then_refuses() -> None:
    client = new_client()
    gid, _ = create(client, schedule=[W6_ROUND])
    assert advance(client, gid) == {"phase": "trading", "round": 1}
    assert advance(client, gid) == {"phase": "settled", "round": 1}
    assert advance(client, gid) == {"phase": "game_over", "round": 1}
    r = client.post(f"/games/{gid}/host/advance")
    assert r.status_code == 409 and isinstance(r.json()["detail"], str)


def test_standard_hint_shows_implied_psi_after_settlement_and_hard_hides_the_badge() -> None:
    client = new_client()
    gid, (a, _) = create(client, schedule=[W6_ROUND], hint_level="standard")
    advance(client, gid)
    assert "implied_psi" not in client.get(f"/games/{gid}/round", params={"player_id": a}).json()
    advance(client, gid)
    settled = client.get(f"/games/{gid}/round", params={"player_id": a}).json()
    assert settled["phase"] == "settled" and settled["implied_psi"] == [
        "7/150",
        "21/25",
        "-1/5",
        "41/150",
    ]  # W6
    assert settled["complete"] is True
    gid2, (a2, _) = create(client, schedule=[W6_ROUND], hint_level="hard")
    advance(client, gid2)
    assert "complete" not in client.get(f"/games/{gid2}/round", params={"player_id": a2}).json()


def test_incomplete_market_has_no_unique_implied_psi() -> None:
    client = new_client()
    gid, (a, _) = create(client, schedule=[INCOMPLETE_ROUND], hint_level="practice")
    advance(client, gid)
    view = client.get(f"/games/{gid}/round", params={"player_id": a}).json()
    assert view["implied_psi"] is None and view["complete"] is False


def test_round_view_shows_only_the_requesting_players_endowment() -> None:
    client = new_client()
    gid, (a, b) = create(client, schedule=[W6_ROUND])
    advance(client, gid)
    va = client.get(f"/games/{gid}/round", params={"player_id": a}).json()
    vb = client.get(f"/games/{gid}/round", params={"player_id": b}).json()
    assert va["endowment"] == {"c0": "2", "states": ["1", "1", "1", "1"]}  # Cautious
    assert vb["endowment"] == {"c0": "2", "states": ["3", "1", "3/10", "0"]}  # Aggressive
    assert "beliefs" not in str(va) and "beliefs" not in str(vb)


def test_api_ids_are_random_and_the_log_maps_them_to_log_ids() -> None:
    client = new_client()
    gid, (a, b) = create(client, schedule=[W6_ROUND])
    gid2, (a2, _) = create(client, schedule=[W6_ROUND])
    assert len({a, b, a2}) == 3 and gid != gid2 and not a.startswith("player-")
    log = client.get(f"/games/{gid}/log").json()
    assert [p["id"] for p in log["players"]] == [a, b]
    assert [p["log_id"] for p in log["players"]] == ["player-1", "player-2"]
    assert a not in str(log["events"])  # API ids never enter the replayable events


def test_live_scores_and_game_over_messages() -> None:
    client = new_client()
    gid, (a, _) = create(client, schedule=[W6_ROUND])
    advance(client, gid)
    with client.websocket_connect(f"/games/{gid}/live?player_id={a}") as ws:
        assert {ws.receive_json()["type"], ws.receive_json()["type"]} == {
            "round_started",
            "quotes_posted",
        }
        advance(client, gid)
        revealed, scores = ws.receive_json(), ws.receive_json()
        assert revealed["type"] == "state_revealed" and scores["type"] == "scores"
        assert scores["you"]["score"] == "0.0" and [s["name"] for s in scores["standings"]] == [
            "Priya",
            "Sam",
        ]
        advance(client, gid)
        assert ws.receive_json()["type"] == "game_over"


def test_rejected_claim_goes_only_to_the_claimant() -> None:
    client = new_client()
    gid, (a, b) = create(client, schedule=[W6_ROUND])
    advance(client, gid)
    with (
        client.websocket_connect(f"/games/{gid}/live?player_id={a}") as ws_a,
        client.websocket_connect(f"/games/{gid}/live?player_id={b}") as ws_b,
    ):
        for ws in (ws_a, ws_b):
            ws.receive_json(), ws.receive_json()
        client.post(
            f"/games/{gid}/arbitrage-claim", json={"player_id": a, "theta": ["0", "0", "0", "0"]}
        )
        own = ws_a.receive_json()
        assert (
            own["type"] == "claim_result"
            and own["valid"] is False
            and "no_gain" in own["failed_conditions"]
        )
        client.post(f"/games/{gid}/arbitrage-claim", json={"player_id": a, "theta": W6_THETA})
        assert ws_b.receive_json()["winner"] == a  # b's first message is the win, not a's rejection


def test_unknown_game_websocket_is_refused() -> None:
    client = new_client()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/games/nope/live?player_id=x") as ws:
            ws.receive_json()


@pytest.mark.parametrize(
    "payload",
    [
        {"seed": "7", "players": PLAYERS},  # strict: a numeric string is not an integer seed
        {
            "seed": 7,
            "players": [{"name": "A", "type": "aggressive"}, {"name": "L", "type": "log"}],
        },  # no Crisis endowment
        {
            "seed": 7,
            "players": PLAYERS,
            "schedule": [{**W6_ROUND, "spread": "1/100"}],
        },  # unknown round setting
        {"seed": 7, "players": PLAYERS, "hint_level": "expert"},
    ],
)
def test_invalid_games_get_plain_language_errors(payload: dict[str, Any]) -> None:
    r = new_client().post("/games", json=payload)
    assert r.status_code in (400, 422)
    assert isinstance(r.json()["detail"], str) and "Traceback" not in r.json()["detail"]


def test_trade_by_unknown_player_is_404() -> None:
    client = new_client()
    gid, _ = create(client, schedule=[W6_ROUND])
    advance(client, gid)
    r = client.post(
        f"/games/{gid}/trade", json={"player_id": "ghost", "theta": ["0", "0", "0", "0"]}
    )
    assert r.status_code == 404 and isinstance(r.json()["detail"], str)
