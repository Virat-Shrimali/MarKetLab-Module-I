"""Market maker, round rules, seeded draws and replay (server/market_maker.py, server/rounds.py + core).

These tests use only behaviour stated in the build document
names are the contract proposed in tests/README.md.

    market_maker.post_quotes(economy, rng, spread=0, defect=False, override=None) -> Quotes
        Quotes: .bid .ask .mid (tuples of Fraction), .defect_asset (int | None)
        ask - bid == spread, mid in the middle.
        defect=False: mid == economy.prices() exactly.  defect=True: exactly ONE price differs from psi D and the
        resulting prices admit an arbitrage (build doc 4.1 step 2).  override: scripted quotes (host console / W6 demo).
    rounds.RoundConfig(index, market, assets, defect, position_cap, bonus, penalty, quote_override=None)
    rounds.default_schedule() -> 12 RoundConfigs
    rounds.Game(seed, players, schedule=None, economy=None, hint_level="standard")
        .players (objects with .id), .open_round() -> Quotes, .submit_trade(pid, theta) -> TradeResult(accepted, reason),
        .submit_claim(pid, theta) -> ClaimResult(valid, winner, bonus, penalty, reason, failed_conditions),
        .close_trade_window(), .reveal_state() -> int, .finish_round() -> RoundResult(state, settlements),
        .standings(), .is_over, .log (list of JSON-safe dicts), Game.replay(log) -> Game,
        .round_index (1-based index of the open round), .current_D (payoff matrix of the open round, Fractions)
    rounds.PhaseError
    Log events are dicts with a "type" key using the build-doc message names (round_started, quotes_posted,
    trade_result, claim_result, state_revealed (key "state": int), scores, game_over)
    all numbers are fraction strings.
"""
from __future__ import annotations

import json
from fractions import Fraction

import numpy as np
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import marketlab_core.arbitrage as arbitrage
import server.market_maker as market_maker
import server.rounds as rounds
from conftest import fvec

pytestmark = pytest.mark.integration

REAL = ("Bond", "A", "B", "C")
W6_QUOTES = fvec("24/25", "19/20", "99/100", "49/50")
W6_THETA = fvec(-39, 10, 30, -2)
TWO = [{"name": "Priya", "type": "cautious"}, {"name": "Sam", "type": "aggressive"}]


def cfg(index=1, market="real", assets=REAL, defect=False, cap=1000, bonus=10, penalty=1, override=None):
    return rounds.RoundConfig(index=index, market=market, assets=tuple(assets), defect=defect,
                              position_cap=Fraction(cap), bonus=Fraction(bonus), penalty=Fraction(penalty),
                              quote_override=override)


def run_round(game, actions=None):
    """open -> actions(game, quotes) -> close -> reveal -> finish
    returns (quotes, result)."""
    q = game.open_round()
    if actions:
        actions(game, q)
    game.close_trade_window()
    game.reveal_state()
    return q, game.finish_round()


# =========================================================== schedule (build doc 4.1-4.2)
class TestSchedule:
    def test_twelve_rounds_three_phases(self):
        s = rounds.default_schedule()
        assert [c.index for c in s] == list(range(1, 13))
        assert {c.market for c in s[0:4]} == {"arrow"} and all(len(c.assets) == 4 for c in s[0:4])
        assert {c.market for c in s[4:8]} == {"real"} and all(tuple(c.assets) == REAL for c in s[4:8])
        assert {c.market for c in s[8:12]} == {"incomplete"} and all(tuple(c.assets) == ("Bond", "A", "B") for c in s[8:12])

    def test_defects_in_rounds_3_6_10(self):
        assert {c.index for c in rounds.default_schedule() if c.defect} == {3, 6, 10}

    def test_position_cap_still_allows_the_published_w6_proof_portfolio(self):
        """Workbook W6 says 'cap position sizes in-game', but Priya's story needs (-39, 10, 30, -2) to be claimable."""
        r6 = rounds.default_schedule()[5]
        assert r6.position_cap >= 39

    def test_bonus_and_penalty_are_positive_so_spam_costs_something(self):
        assert all(c.bonus > 0 and c.penalty > 0 for c in rounds.default_schedule())


# =========================================================== market maker
class TestMarketMaker:
    def test_no_defect_quotes_are_exactly_psi_D(self, economy_obj):
        q = market_maker.post_quotes(economy_obj, np.random.default_rng(1))
        assert tuple(q.mid) == tuple(economy_obj.prices()) and q.defect_asset is None
        assert tuple(q.bid) == tuple(q.ask) == tuple(q.mid)                     # default spread is zero

    def test_spread_is_symmetric_and_exact(self, economy_obj):
        sp = Fraction(1, 50)
        q = market_maker.post_quotes(economy_obj, np.random.default_rng(1), spread=sp)
        assert all(a - b == sp for a, b in zip(q.ask, q.bid))
        assert all((a + b) / 2 == m for a, b, m in zip(q.ask, q.bid, q.mid))
        assert tuple(q.mid) == tuple(economy_obj.prices())

    @pytest.mark.parametrize("seed", range(25))
    @pytest.mark.parametrize("assets", [REAL, ("Bond", "A", "B")])
    def test_a_defect_changes_exactly_one_price_and_always_creates_an_arbitrage(self, economy_obj, seed, assets):
        eco = economy_obj.with_assets(list(assets))
        q = market_maker.post_quotes(eco, np.random.default_rng(seed), defect=True)
        differing = [i for i, (m, s) in enumerate(zip(q.mid, eco.prices())) if m != s]
        assert differing == [q.defect_asset] and len(differing) == 1
        theta = arbitrage.find_arbitrage(eco.D, q.mid)
        assert theta is not None, "defect must break strict positivity of psi, not just nudge a price"
        assert arbitrage.check_claim(eco.D, q.mid, theta).valid

    def test_defect_on_arrow_securities(self, economy_obj):
        eco = economy_obj.arrow_securities()
        for seed in range(10):
            q = market_maker.post_quotes(eco, np.random.default_rng(seed), defect=True)
            assert arbitrage.find_arbitrage(eco.D, q.mid) is not None

    def test_same_seed_same_quotes_and_rng_is_consumed_deterministically(self, economy_obj):
        a = market_maker.post_quotes(economy_obj, np.random.default_rng(5), defect=True)
        b = market_maker.post_quotes(economy_obj, np.random.default_rng(5), defect=True)
        assert a == b

    def test_override_posts_scripted_prices_verbatim(self, economy_obj):
        q = market_maker.post_quotes(economy_obj, np.random.default_rng(0), override=W6_QUOTES)
        assert tuple(q.mid) == W6_QUOTES
        assert arbitrage.check_claim(economy_obj.D, q.mid, W6_THETA).valid       # the book's proof portfolio works

    @settings(max_examples=40, suppress_health_check=[HealthCheck.function_scoped_fixture])   # economy is never mutated
    @given(theta=st.lists(st.integers(-6, 6), min_size=4, max_size=4), sp=st.sampled_from([0, 1, 5, 50]))
    def test_bid_ask_quotes_without_a_defect_cannot_be_exploited(self, economy_obj, theta, sp):
        """Trading at ask for longs and bid for shorts costs at least the mid cost, and mid prices psi D admit no
        arbitrage (easy direction of Thm 5.1), so no portfolio is an arbitrage at executable prices (book p.96)."""
        q = market_maker.post_quotes(economy_obj, np.random.default_rng(0), spread=Fraction(sp, 1000))
        cost = sum((q.ask[i] if t > 0 else q.bid[i]) * t for i, t in enumerate(theta))
        pay = [sum(economy_obj.D[w][i] * t for i, t in enumerate(theta)) for w in range(4)]
        arb = cost <= 0 and all(x >= 0 for x in pay) and (cost < 0 or any(x > 0 for x in pay))
        assert not arb


# =========================================================== round rules
class TestRoundRules:
    def game(self, **kw):
        return rounds.Game(seed=3, players=TWO, schedule=[cfg(override=W6_QUOTES, **kw)])

    def test_first_valid_claim_wins_and_a_later_valid_claim_does_not(self):
        g = self.game()
        a, b = (p.id for p in g.players)
        g.open_round()
        r1 = g.submit_claim(a, W6_THETA)
        r2 = g.submit_claim(b, W6_THETA)
        assert (r1.valid, r1.winner, r1.bonus) == (True, True, Fraction(10))
        assert (r2.valid, r2.winner, r2.bonus, r2.penalty) == (True, False, 0, 0)     # valid but late: no penalty

    def test_invalid_claim_is_penalised_and_does_not_block_a_later_valid_one(self):
        g = self.game()
        a, _ = (p.id for p in g.players)
        g.open_round()
        bad = g.submit_claim(a, fvec(0, 0, 0, 0))
        assert bad.valid is False and bad.penalty == 1 and bad.bonus == 0 and bad.reason
        assert "no_gain" in bad.failed_conditions
        good = g.submit_claim(a, W6_THETA)
        assert good.winner is True

    def test_claims_are_checked_exactly_against_the_quotes_that_were_posted(self):
        # same portfolio, correct quotes (no planted defect): costs +0.24, so it is refused with the reason.
        g = rounds.Game(seed=3, players=TWO, schedule=[cfg()])
        a, _ = (p.id for p in g.players)
        g.open_round()
        r = g.submit_claim(a, W6_THETA)
        assert r.valid is False and "cost" in r.failed_conditions and "costs" in r.reason

    def test_repeated_invalid_claims_accumulate_penalties(self):
        g = self.game()
        a, _ = (p.id for p in g.players)
        g.open_round()
        for _ in range(3):
            g.submit_claim(a, fvec(1, 0, 0, 0))
        g.close_trade_window()
        g.reveal_state()
        res = g.finish_round()
        assert res.settlements[a].penalty == 3 and res.settlements[a].bonus == 0

    def test_bonus_and_penalty_appear_in_settlement(self):
        g = self.game()
        a, b = (p.id for p in g.players)
        _, res = run_round(g, lambda g_, q: (g_.submit_claim(a, W6_THETA), g_.submit_claim(b, fvec(0, 0, 0, 0))))
        assert (res.settlements[a].bonus, res.settlements[a].penalty) == (10, 0)
        assert (res.settlements[b].bonus, res.settlements[b].penalty) == (0, 1)

    def test_trade_budget_is_enforced_on_the_server(self):
        g = self.game()
        a, _ = (p.id for p in g.players)
        g.open_round()
        assert g.submit_trade(a, fvec(1, 0, 0, 0)).accepted is True            # costs 0.96 <= wealth today (2)
        r = g.submit_trade(a, fvec(100, 0, 0, 0))                              # costs 96
        assert r.accepted is False and "budget" in r.reason.lower()

    def test_position_limit_is_enforced(self):
        g = rounds.Game(seed=3, players=TWO, schedule=[cfg(cap=50, override=W6_QUOTES)])
        a, _ = (p.id for p in g.players)
        g.open_round()
        r = g.submit_trade(a, fvec(-51, 0, 0, 0))                              # negative cost, so only the limit can fail
        assert r.accepted is False and "limit" in r.reason.lower()

    def test_malformed_trade_raises_instead_of_being_accepted(self):
        g = self.game()
        a, _ = (p.id for p in g.players)
        g.open_round()
        with pytest.raises(ValueError):
            g.submit_trade(a, fvec(1, 2))                                      # wrong length

    def test_state_draw_cannot_happen_while_the_trade_window_is_open(self):
        g = self.game()
        g.open_round()
        with pytest.raises(rounds.PhaseError):
            g.reveal_state()

    def test_rounds_cannot_overlap(self):
        g = rounds.Game(seed=3, players=TWO, schedule=[cfg(), cfg(index=2)])
        g.open_round()
        with pytest.raises(rounds.PhaseError):
            g.open_round()

    def test_actions_after_the_window_closes_are_rejected_with_a_reason(self):
        g = self.game()
        a, _ = (p.id for p in g.players)
        g.open_round()
        g.close_trade_window()
        t = g.submit_trade(a, fvec(1, 0, 0, 0))
        c = g.submit_claim(a, W6_THETA)
        assert t.accepted is False and "closed" in t.reason.lower()
        assert c.valid is False and c.winner is False and "closed" in c.reason.lower()

    def test_settlement_payoff_is_exactly_D_theta_in_the_drawn_state(self, economy_obj):
        g = rounds.Game(seed=11, players=TWO, schedule=[cfg(override=None)])
        a, _ = (p.id for p in g.players)
        theta = fvec(1, 0, 0, 1)                                               # Bond + Stock C
        _, res = run_round(g, lambda g_, q: g_.submit_trade(a, theta))
        want = sum(economy_obj.D[res.state][i] * theta[i] for i in range(4))
        assert res.settlements[a].payoff == want


# =========================================================== seeded draws and replay
class TestSeededDraws:
    def states(self, seed, n=12):
        g = rounds.Game(seed=seed, players=TWO, schedule=[cfg(index=i + 1) for i in range(n)])
        return [run_round(g)[1].state for _ in range(n)]

    def test_same_seed_same_sequence_of_states(self):
        assert self.states(2026) == self.states(2026)

    def test_different_seeds_give_different_sequences(self):
        base = self.states(1)
        assert any(self.states(s) != base for s in (2, 3, 4, 5, 6))

    def test_draws_follow_the_true_probabilities(self, economy_obj):
        n = 2000
        s = self.states(99, n)
        for w, p in enumerate(economy_obj.p):
            assert abs(s.count(w) / n - float(p)) < 0.05                       # >4 sigma for every state


def play_scripted_game(seed):
    """Deterministic bot: Priya claims whatever arbitrage the quotes admit, Sam copies one step later."""
    g = rounds.Game(seed=seed, players=TWO)
    a, b = (p.id for p in g.players)
    claimed = {}
    while not g.is_over:
        q = g.open_round()
        eco_D = g.current_D
        theta = arbitrage.find_arbitrage(eco_D, q.mid)
        if theta is not None:
            claimed[g.round_index] = (g.submit_claim(a, theta), g.submit_claim(b, theta))
        g.submit_trade(a, tuple(Fraction(0) for _ in q.mid))
        g.close_trade_window()
        g.reveal_state()
        g.finish_round()
    return g, claimed


class TestFullGameAndReplay:
    def test_twelve_rounds_play_through_and_only_defect_rounds_are_claimable(self):
        g, claimed = play_scripted_game(2026)
        assert set(claimed) == {3, 6, 10}
        for first, second in claimed.values():
            assert first.winner is True and second.winner is False and second.valid is True
        assert g.is_over and g.log[-1]["type"] == "game_over"
        assert sum(e["type"] == "state_revealed" for e in g.log) == 12

    def test_log_is_json_safe_and_replays_identically(self):
        g, _ = play_scripted_game(2026)
        wire = json.loads(json.dumps(g.log))                                   # no Fraction/numpy objects inside
        assert wire == g.log
        again = rounds.Game.replay(wire)
        assert again.log == g.log
        assert again.standings() == g.standings()

    def test_same_seed_and_same_actions_give_identical_logs(self):
        assert play_scripted_game(7)[0].log == play_scripted_game(7)[0].log

    def test_different_seed_changes_the_log(self):
        assert play_scripted_game(7)[0].log != play_scripted_game(8)[0].log

    def test_replay_rejects_a_log_whose_state_draw_was_tampered_with(self):
        g, _ = play_scripted_game(2026)
        wire = json.loads(json.dumps(g.log))
        ev = next(e for e in wire if e["type"] == "state_revealed")
        ev["state"] = (ev["state"] + 1) % 4
        with pytest.raises(ValueError):
            rounds.Game.replay(wire)
