"""Agent-written tests for server/rounds.py beyond tests/integration/test_game_flow.py.

Follows game-rules.md section 9: belief generator, scoring (section 6 example), consumption rule,
replace semantics, cap on trades but not claims, fresh rounds, zero spread, lobby validation,
state machine errors and replay robustness. Data is written out; nothing is read from tests/.
"""

from __future__ import annotations

import json
from fractions import Fraction

import numpy as np
import pytest

import server.rounds as rounds
from marketlab_core.economy import load_economy

F = Fraction
P = (F(3, 10), F(45, 100), F(18, 100), F(7, 100))
W6_QUOTES = (F(24, 25), F(19, 20), F(99, 100), F(49, 50))
W6_THETA = (F(-39), F(10), F(30), F(-2))
REAL = ("Bond", "A", "B", "C")
TABLE_ROUNDING = 5e-4  # game-rules.md section 6 values are printed to 3 decimals
LOG_AND_CAUTIOUS = [{"name": "Lee", "type": "log"}, {"name": "Cy", "type": "cautious"}]


def cfg(
    index: int = 1,
    cap: int = 50,
    override: tuple[Fraction, ...] | None = None,
    defect: bool = False,
) -> rounds.RoundConfig:
    return rounds.RoundConfig(
        index=index,
        market="real",
        assets=REAL,
        defect=defect,
        position_cap=F(cap),
        bonus=F(1, 10),
        penalty=F(1, 100),
        quote_override=override,
    )


def one_round(players: list[dict[str, str]] = LOG_AND_CAUTIOUS, **kw: object) -> rounds.Game:
    g = rounds.Game(seed=4, players=players, schedule=[cfg(**kw)])  # type: ignore[arg-type]
    g.open_round()
    return g


def finish(g: rounds.Game) -> rounds.RoundResult:
    g.close_trade_window()
    g.reveal_state()
    return g.finish_round()


# ------------------------------------------------------------------------------------- beliefs
@pytest.mark.parametrize(
    "kind, max_dev",
    [("balanced", F(2, 100)), ("cautious", F(5, 100)), ("aggressive", F(5, 100)), ("log", F(1))],
)
def test_beliefs_are_exact_probabilities_within_the_type_bounds(
    kind: str, max_dev: Fraction
) -> None:
    ptype = rounds.PLAYER_TYPES[kind]
    for seed in range(500):
        q = rounds.generate_beliefs(P, ptype, np.random.Generator(np.random.PCG64(seed)))
        assert sum(q) == 1 and all(x > 0 for x in q) and all(type(x) is Fraction for x in q)
        assert max(abs(a - b) for a, b in zip(q, P, strict=True)) <= max_dev


def test_beliefs_are_deterministic_per_seed_and_private() -> None:
    a = rounds.Game(seed=9, players=LOG_AND_CAUTIOUS)
    b = rounds.Game(seed=9, players=LOG_AND_CAUTIOUS)
    assert [p.beliefs for p in a.players] == [p.beliefs for p in b.players]
    assert "beliefs" not in json.dumps(a.log)


def test_tilts_point_the_right_way_on_average() -> None:
    def mean(kind: str) -> list[Fraction]:
        draws = [
            rounds.generate_beliefs(
                P, rounds.PLAYER_TYPES[kind], np.random.Generator(np.random.PCG64(s))
            )
            for s in range(400)
        ]
        return [sum(d[i] for d in draws) / len(draws) for i in range(4)]

    cautious, aggressive = mean("cautious"), mean("aggressive")
    assert cautious[2] + cautious[3] > P[2] + P[3]  # more mass on Recession + Crisis
    assert aggressive[0] > P[0]  # more mass on Boom


# ------------------------------------------------------------------------------------- scoring
def test_no_trade_scores_zero_and_ce_fields_are_floats() -> None:
    res = finish(one_round())
    for s in res.settlements.values():
        assert s.score == 0.0 and s.ce_final == s.ce_baseline and type(s.score) is float


def test_log_insurance_example_scores_the_game_rules_gain_in_the_drawn_state() -> None:
    """game-rules.md 6: Log buys 0.5 Bond at 0.96 (cost 0.48); gain by state +0.086/-0.061/+0.086/+0.882."""
    gain = (0.086, -0.061, 0.086, 0.882)
    seen = set()
    for seed in range(40):
        g = rounds.Game(seed=seed, players=LOG_AND_CAUTIOUS, schedule=[cfg()])
        g.open_round()
        assert g.submit_trade("player-1", (F(1, 2), 0, 0, 0)).accepted
        res = finish(g)
        s = res.settlements["player-1"]
        assert s.cost == F(48, 100)
        assert abs(s.score - gain[res.state]) <= TABLE_ROUNDING
        seen.add(res.state)
    assert len(seen) >= 3


def test_bonus_and_penalty_enter_the_score() -> None:
    g = one_round(override=W6_QUOTES)
    assert g.submit_claim("player-2", W6_THETA).winner
    g.submit_claim("player-1", (0, 0, 0, 0))
    res = finish(g)
    assert res.settlements["player-2"].score == pytest.approx(0.1)
    assert res.settlements["player-1"].score == pytest.approx(-0.01)
    assert g.standings() == {
        "player-1": res.settlements["player-1"].score,
        "player-2": res.settlements["player-2"].score,
    }


# ------------------------------------------------------------------------------------- trade rules
def test_consumption_rule_allows_zero_and_names_the_negative_state() -> None:
    g = one_round()
    # Log type: Boom endowment 1. Short 1/3 of stock C (pays 3 in Boom): Boom consumption exactly 0.
    assert g.submit_trade("player-1", (0, 0, 0, F(-1, 3))).accepted
    r = g.submit_trade("player-1", (0, 0, 0, F(-1, 2)))
    assert not r.accepted and r.reason is not None and "Boom" in r.reason


def test_replace_semantics_keep_only_the_last_accepted_trade() -> None:
    g = one_round()
    assert g.submit_trade("player-2", (F(1, 2), 0, 0, 0)).accepted
    assert g.submit_trade("player-2", (0, F(1, 4), 0, 0)).accepted
    assert not g.submit_trade("player-2", (100, 0, 0, 0)).accepted  # rejected: position unchanged
    assert finish(g).settlements["player-2"].theta == (0, F(1, 4), 0, 0)


def test_cap_applies_to_trades_but_not_to_claims() -> None:
    g = one_round(cap=10, override=W6_QUOTES)
    assert g.submit_claim("player-2", W6_THETA).valid  # |-39| > 10, still a valid claim
    r = g.submit_trade("player-2", W6_THETA)
    assert not r.accepted and r.reason is not None and "limit" in r.reason


def test_each_round_starts_fresh_from_the_endowment() -> None:
    g = rounds.Game(seed=1, players=LOG_AND_CAUTIOUS, schedule=[cfg(1), cfg(2)])
    g.open_round()
    assert g.submit_trade("player-2", (F(1, 2), 0, 0, 0)).accepted
    finish(g)
    g.open_round()
    second = finish(g).settlements["player-2"]
    assert second.theta == (0, 0, 0, 0) and second.consumption_today == 2


def test_claim_after_close_is_refused_without_penalty() -> None:
    g = one_round(override=W6_QUOTES)
    g.close_trade_window()
    c = g.submit_claim("player-1", (0, 0, 0, 0))
    assert not c.valid and c.penalty == 0 and c.reason is not None and "closed" in c.reason


# ------------------------------------------------------------------------------------- schedule and quotes
def test_default_schedule_matches_game_rules() -> None:
    s = rounds.default_schedule()
    assert all(c.position_cap == 50 and c.bonus == F(1, 10) and c.penalty == F(1, 100) for c in s)


def test_every_default_round_posts_zero_spread() -> None:
    g = rounds.Game(seed=2026, players=LOG_AND_CAUTIOUS)
    while not g.is_over:
        q = g.open_round()
        assert q.bid == q.ask == q.mid
        finish(g)


def test_lobby_without_crisis_endowment_is_rejected() -> None:
    with pytest.raises(ValueError, match="Crisis"):
        rounds.Game(
            seed=1, players=[{"name": "A", "type": "aggressive"}, {"name": "L", "type": "log"}]
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"seed": -1},
        {"seed": True},
        {"players": []},
        {"players": [{"name": "X", "type": "wizard"}]},
        {"players": [{"name": "", "type": "log"}]},
        {"hint_level": "expert"},
        {"schedule": [cfg(index=2)]},
        {
            "economy": load_economy(
                {"states": ["S"], "assets": ["X"], "p": ["1"], "psi": ["1/2"], "D": [["1"]]}
            )
        },
    ],
)
def test_invalid_game_settings_are_rejected(kwargs: dict[str, object]) -> None:
    settings: dict[str, object] = {"seed": 1, "players": LOG_AND_CAUTIOUS} | kwargs
    with pytest.raises(ValueError):
        rounds.Game(**settings)  # type: ignore[arg-type]


def test_round_config_rejects_defect_with_override_and_unknown_assets() -> None:
    with pytest.raises(ValueError):
        cfg(override=W6_QUOTES, defect=True)
    with pytest.raises(ValueError):
        rounds.Game(
            seed=1,
            players=LOG_AND_CAUTIOUS,
            schedule=[rounds.RoundConfig(1, "real", ("Bond", "Z"), False, F(50), F(1), F(1))],
        )


# ------------------------------------------------------------------------------------- state machine and replay
def test_phase_errors_and_unknown_players() -> None:
    g = rounds.Game(seed=1, players=LOG_AND_CAUTIOUS, schedule=[cfg()])
    with pytest.raises(rounds.PhaseError):
        g.submit_trade("player-1", (0, 0, 0, 0))  # no round open yet
    for action in (g.close_trade_window, g.reveal_state, g.finish_round):
        with pytest.raises(rounds.PhaseError):
            action()
    g.open_round()
    with pytest.raises(rounds.UnknownPlayerError):
        g.submit_claim("ghost", (0, 0, 0, 0))
    finish(g)
    assert g.is_over and g.phase is rounds.Phase.GAME_OVER
    with pytest.raises(rounds.PhaseError):
        g.open_round()


def test_replay_rejects_logs_that_were_edited_or_truncated() -> None:
    g = one_round(override=W6_QUOTES)
    g.submit_claim("player-1", W6_THETA)
    finish(g)
    wire = json.loads(json.dumps(g.log))
    assert rounds.Game.replay(wire).log == g.log
    edited = json.loads(json.dumps(g.log))
    next(e for e in edited if e["type"] == "claim_result")["winner"] = False
    for bad in (edited, wire[1:], wire + [{"type": "mystery"}]):
        with pytest.raises(ValueError):
            rounds.Game.replay(bad)


def test_log_numbers_are_strings_or_ints() -> None:
    g = rounds.Game(seed=3, players=LOG_AND_CAUTIOUS)
    while not g.is_over:
        g.open_round()
        finish(g)

    def walk(x: object) -> None:
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        else:
            assert x is None or isinstance(x, (str, bool, int)) and not isinstance(x, float)

    walk(g.log)
