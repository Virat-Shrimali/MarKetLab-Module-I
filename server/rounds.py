"""Rounds: schedule, players, the round state machine, trades, claims, scoring, log and replay.

Specification: ``docs/game-rules.md`` sections 2, 3, 5 and 6, ADR-010 to ADR-013; contract:
``tests/integration/test_game_flow.py``.

State machine (explicit, one phase at a time)::

    LOBBY --open_round--> TRADING --close_trade_window--> CLOSED --reveal_state--> REVEALED
      ^                                                                             |
      +---------------- SETTLED <------------------ finish_round -------------------+
                           |  (after the last round)
                           +--> GAME_OVER

Determinism: one ``numpy.random.Generator(PCG64(seed))`` per game, consumed in a fixed order
(beliefs for each player at creation; two draws per planted defect when a round opens; one draw
per state reveal). Every transition appends a JSON-safe event to :attr:`Game.log`;
:meth:`Game.replay` re-runs the recorded actions from the seed and must reproduce the log exactly.
Exact quantities are logged as fraction strings; certainty equivalents (irrational) are logged as
the decimal text of their float value.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from fractions import Fraction
from typing import Any

import numpy as np

from marketlab_core.arbitrage import check_claim
from marketlab_core.economy import Economy, load_economy, to_fraction, to_vector
from marketlab_core.equilibrium import certainty_equivalent, expected_certainty_equivalent
from server.market_maker import Quotes, post_quotes

__all__ = [
    "BETA_PLAY",
    "DEFAULT_ECONOMY_CONFIG",
    "PLAYER_TYPES",
    "ClaimResult",
    "Game",
    "Phase",
    "PhaseError",
    "Player",
    "PlayerType",
    "RoundConfig",
    "RoundResult",
    "Settlement",
    "TradeResult",
    "UnknownPlayerError",
    "default_schedule",
    "generate_beliefs",
]

Vector = tuple[Fraction, ...]
Event = dict[str, Any]

# game-rules.md 2.3: time preference used for scores (prices come from the fixed psi).
BETA_PLAY = Fraction(96, 100)
# game-rules.md 3 and ADR-013.
DEFAULT_POSITION_CAP = Fraction(50)
DEFAULT_BONUS = Fraction(1, 10)
DEFAULT_PENALTY = Fraction(1, 100)
DEFECT_ROUNDS = (3, 6, 10)
MARKETS = ("arrow", "real", "incomplete")
HINT_LEVELS = ("practice", "standard", "hard")

# Build document section 3: the Module 1 economy (game configuration, not a test fixture).
DEFAULT_ECONOMY_CONFIG: dict[str, object] = {
    "states": ["Boom", "Normal", "Recession", "Crisis"],
    "assets": ["Bond", "A", "B", "C"],
    "p": ["0.30", "0.45", "0.18", "0.07"],
    "psi": ["0.20", "0.38", "0.24", "0.14"],
    "D": [
        ["1", "1.8", "0.9", "3.0"],
        ["1", "1.1", "1.0", "1.0"],
        ["1", "0.7", "1.1", "0.0"],
        ["1", "0.3", "1.2", "0.0"],
    ],
}
REAL_ASSETS = ("Bond", "A", "B", "C")
INCOMPLETE_ASSETS = ("Bond", "A", "B")


class PhaseError(RuntimeError):
    """An action was attempted in the wrong phase of the round state machine."""


class UnknownPlayerError(ValueError):
    """The player id does not belong to this game."""


class Phase(Enum):
    LOBBY = "lobby"
    TRADING = "trading"
    CLOSED = "closed"
    REVEALED = "revealed"
    SETTLED = "settled"
    GAME_OVER = "game_over"


# ------------------------------------------------------------------------------------- player types
@dataclass(frozen=True)
class PlayerType:
    """A participant type (game-rules.md 2.1 / build document 3.3).

    ``noise_width`` is W in game-rules.md 2.4 (epsilon = k/1000, k uniform in [-W, W]); ``tilt``
    is ``"recession_crisis"`` (Cautious), ``"boom"`` (Aggressive) or ``None``.
    """

    name: str
    gamma: Fraction
    c0: Fraction
    endowment: Vector
    noise_width: int
    tilt: str | None


PLAYER_TYPES: dict[str, PlayerType] = {
    "cautious": PlayerType(
        "cautious", Fraction(4), Fraction(2), (Fraction(1),) * 4, 20, "recession_crisis"
    ),
    "balanced": PlayerType(
        "balanced",
        Fraction(2),
        Fraction(2),
        (Fraction(3, 2), Fraction(1), Fraction(4, 5), Fraction(1, 2)),
        20,
        None,
    ),
    "aggressive": PlayerType(
        "aggressive",
        Fraction(1, 2),
        Fraction(2),
        (Fraction(3), Fraction(1), Fraction(3, 10), Fraction(0)),
        20,
        "boom",
    ),
    "log": PlayerType(
        "log",
        Fraction(1),
        Fraction(2),
        (Fraction(1), Fraction(2), Fraction(1), Fraction(0)),
        150,
        None,
    ),
}
TILT_MAX_PER_MILLE = 40  # game-rules.md 2.4: g = k/1000 with k uniform in [0, 40]


def generate_beliefs(
    p: Sequence[Fraction], player_type: PlayerType, rng: np.random.Generator
) -> Vector:
    """Seeded exact beliefs (game-rules.md 2.4).

    1. For each state draw an integer ``k`` uniformly in ``[-W, W]``; ``q = normalise(p * (1 + k/1000))``.
    2. Cautious / Aggressive: draw ``k`` in ``[0, 40]``, ``g = k/1000``. Cautious moves mass ``g`` from
       states {1, 2} (Boom, Normal) to {3, 4} (Recession, Crisis); Aggressive from {2, 3, 4} to
       {1} (Boom); in each group in proportion to current mass.
    3. Raise if any belief is not strictly positive (never silently fixed).

    RNG use: ``Omega`` draws, plus one for a tilted type. Beliefs are exact and sum to 1.
    """
    width = player_type.noise_width
    noisy = [x * (1 + Fraction(int(rng.integers(-width, width + 1)), 1000)) for x in p]
    total = sum(noisy, Fraction(0))
    q = [x / total for x in noisy]
    if player_type.tilt is not None:
        g = Fraction(int(rng.integers(0, TILT_MAX_PER_MILLE + 1)), 1000)
        source, target = (
            ((0, 1), (2, 3)) if player_type.tilt == "recession_crisis" else ((1, 2, 3), (0,))
        )
        source_mass = sum((q[i] for i in source), Fraction(0))
        target_mass = sum((q[i] for i in target), Fraction(0))
        moved = list(q)
        for i in source:
            moved[i] -= g * q[i] / source_mass
        for i in target:
            moved[i] += g * q[i] / target_mass
        q = moved
    if any(x <= 0 for x in q) or sum(q, Fraction(0)) != 1:
        raise ValueError(f"generated beliefs are not a strictly positive probability vector: {q}")
    return tuple(q)


@dataclass(frozen=True)
class Player:
    """A seated player. ``beliefs`` are private: never logged or sent to other players."""

    id: str
    name: str
    type: PlayerType
    beliefs: Vector = field(repr=False)


# ------------------------------------------------------------------------------------- schedule
@dataclass(frozen=True)
class RoundConfig:
    """One round of the schedule (game-rules.md 3 and 4; build document 4.2).

    ``market`` is ``"arrow"`` (the Arrow securities named in ``assets``), ``"real"`` or
    ``"incomplete"`` (a subset of the economy's assets). ``quote_override`` posts scripted mid prices
    (W6 demo) and cannot be combined with ``defect``.
    """

    index: int
    market: str
    assets: tuple[str, ...]
    defect: bool
    position_cap: Fraction
    bonus: Fraction
    penalty: Fraction
    quote_override: tuple[Fraction, ...] | None = None

    def __post_init__(self) -> None:
        if isinstance(self.index, bool) or not isinstance(self.index, int) or self.index < 1:
            raise ValueError(f"round index must be a positive integer, got {self.index!r}")
        if self.market not in MARKETS:
            raise ValueError(f"market must be one of {MARKETS}, got {self.market!r}")
        assets = tuple(self.assets)
        if (
            not assets
            or not all(isinstance(a, str) and a for a in assets)
            or len(set(assets)) != len(assets)
        ):
            raise ValueError("assets must be distinct non-empty names")
        cap, bonus, penalty = (
            to_fraction(x) for x in (self.position_cap, self.bonus, self.penalty)
        )
        if cap <= 0 or bonus < 0 or penalty < 0:
            raise ValueError("position_cap must be > 0; bonus and penalty must be >= 0")
        if not isinstance(self.defect, bool):
            raise ValueError("defect must be a bool")
        override = None if self.quote_override is None else to_vector(self.quote_override)
        if override is not None:
            if self.defect:
                raise ValueError("a round cannot both plant a defect and post scripted quotes")
            if len(override) != len(assets):
                raise ValueError(
                    f"quote_override has {len(override)} prices for {len(assets)} assets"
                )
        object.__setattr__(self, "assets", assets)
        object.__setattr__(self, "position_cap", cap)
        object.__setattr__(self, "bonus", bonus)
        object.__setattr__(self, "penalty", penalty)
        object.__setattr__(self, "quote_override", override)

    def to_config(self) -> Event:
        """JSON-safe form (fraction strings), inverse of :meth:`from_config`."""
        return {
            "index": self.index,
            "market": self.market,
            "assets": list(self.assets),
            "defect": self.defect,
            "position_cap": str(self.position_cap),
            "bonus": str(self.bonus),
            "penalty": str(self.penalty),
            "quote_override": None
            if self.quote_override is None
            else [str(x) for x in self.quote_override],
        }

    @classmethod
    def from_config(cls, config: Mapping[str, Any]) -> RoundConfig:
        """Build from a JSON-style mapping; cap, bonus and penalty default to game-rules.md values."""
        allowed = {
            "index",
            "market",
            "assets",
            "defect",
            "position_cap",
            "bonus",
            "penalty",
            "quote_override",
        }
        unknown = sorted(set(config) - allowed)
        if unknown:
            raise ValueError(f"unknown round settings {unknown}")
        assets = config.get("assets")
        if not isinstance(assets, Sequence) or isinstance(assets, str):
            raise ValueError("assets must be a list of names")
        return cls(
            index=config["index"],
            market=config["market"],
            assets=tuple(assets),
            defect=config.get("defect", False),
            position_cap=config.get("position_cap", DEFAULT_POSITION_CAP),
            bonus=config.get("bonus", DEFAULT_BONUS),
            penalty=config.get("penalty", DEFAULT_PENALTY),
            quote_override=config.get("quote_override"),
        )


def default_schedule(economy: Economy | None = None) -> list[RoundConfig]:
    """The 12-round Module 1 schedule (build document 4.2, game-rules.md 3/4.2, ADR-013).

    Rounds 1-4 Arrow securities, 5-8 real assets (Bond, A, B, C), 9-12 incomplete (Bond, A, B);
    defects in rounds 3, 6, 10; position cap 50, bonus 0.10, penalty 0.01 in every round.
    """
    eco = economy if economy is not None else load_economy(DEFAULT_ECONOMY_CONFIG)
    arrow = eco.arrow_securities().assets
    schedule: list[RoundConfig] = []
    for index in range(1, 13):
        market = "arrow" if index <= 4 else ("real" if index <= 8 else "incomplete")
        assets = (
            arrow if market == "arrow" else (REAL_ASSETS if market == "real" else INCOMPLETE_ASSETS)
        )
        schedule.append(
            RoundConfig(
                index=index,
                market=market,
                assets=tuple(assets),
                defect=index in DEFECT_ROUNDS,
                position_cap=DEFAULT_POSITION_CAP,
                bonus=DEFAULT_BONUS,
                penalty=DEFAULT_PENALTY,
            )
        )
    return schedule


# ------------------------------------------------------------------------------------- results
@dataclass(frozen=True)
class TradeResult:
    accepted: bool
    reason: str | None


@dataclass(frozen=True)
class ClaimResult:
    valid: bool
    winner: bool
    bonus: Fraction
    penalty: Fraction
    reason: str | None
    failed_conditions: tuple[str, ...]


@dataclass(frozen=True)
class Settlement:
    """One player's round outcome (game-rules.md 6).

    ``payoff = (D theta)_state``; ``score = ce_final - ce_baseline + bonus - penalty`` in c0 units.
    ``expected_ce_gain_*`` are debrief diagnostics (expected-utility CE gain under the player's own
    beliefs and under the true probabilities).
    """

    theta: Vector
    cost: Fraction
    payoff: Fraction
    consumption_today: Fraction
    consumption_state: Fraction
    bonus: Fraction
    penalty: Fraction
    ce_final: float
    ce_baseline: float
    score: float
    expected_ce_gain_beliefs: float
    expected_ce_gain_true: float


@dataclass(frozen=True)
class RoundResult:
    index: int
    state: int
    settlements: dict[str, Settlement]


@dataclass
class _RoundState:
    config: RoundConfig
    economy: Economy
    quotes: Quotes
    positions: dict[str, Vector]
    penalties: dict[str, Fraction]
    winner: str | None = None
    state: int | None = None


def _frac_list(xs: Sequence[Fraction]) -> list[str]:
    return [str(x) for x in xs]


def _float_text(x: float) -> str:
    """Decimal text of a float (parseable by Fraction); used for certainty equivalents."""
    return repr(float(x))


# ------------------------------------------------------------------------------------- the game
class Game:
    """One seeded game: players, schedule, round state machine, scoring and log.

    Args:
        seed: non-negative integer seed of the game's ``numpy.random.Generator(PCG64(seed))``.
        players: ``[{"name": str, "type": "cautious" | "balanced" | "aggressive" | "log"}, ...]``.
        schedule: list of :class:`RoundConfig` (indices 1, 2, ... in order); default 12 rounds.
        economy: the economy (4 states, matching the player types); default build document 3.
        hint_level: ``"practice"``, ``"standard"`` or ``"hard"`` (game-rules.md 5).

    Raises:
        ValueError: invalid seed, players, schedule, economy or hint level, or a lobby with zero
            aggregate endowment in some state (game-rules.md 2.5).
    """

    def __init__(
        self,
        seed: int,
        players: Sequence[Mapping[str, Any]],
        schedule: Sequence[RoundConfig] | None = None,
        economy: Economy | None = None,
        hint_level: str = "standard",
    ) -> None:
        if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
            raise ValueError(f"seed must be a non-negative integer, got {seed!r}")
        if hint_level not in HINT_LEVELS:
            raise ValueError(f"hint_level must be one of {HINT_LEVELS}, got {hint_level!r}")
        self.economy = economy if economy is not None else load_economy(DEFAULT_ECONOMY_CONFIG)
        if not isinstance(self.economy, Economy):
            raise ValueError("economy must be a marketlab_core.economy.Economy")
        if self.economy.n_states != 4:
            raise ValueError("the Module 1 player types need an economy with exactly 4 states")
        self.schedule = list(schedule) if schedule is not None else default_schedule(self.economy)
        if not self.schedule:
            raise ValueError("the schedule must contain at least one round")
        for position, config in enumerate(self.schedule, start=1):
            if not isinstance(config, RoundConfig):
                raise ValueError("schedule entries must be RoundConfig")
            if config.index != position:
                raise ValueError(f"round {position} of the schedule has index {config.index}")
            self._round_economy(
                config
            )  # validates the assets against the economy now, not mid-game

        self.seed = seed
        self.hint_level = hint_level
        self._rng = np.random.Generator(np.random.PCG64(seed))
        self.players = self._seat(players)
        self._by_id = {p.id: p for p in self.players}
        self.phase = Phase.LOBBY
        self._next = 0
        self._round: _RoundState | None = None
        self._totals: dict[str, list[float]] = {p.id: [] for p in self.players}
        self.log: list[Event] = []
        self._emit(
            "game_created",
            seed=seed,
            hint_level=hint_level,
            players=[{"id": p.id, "name": p.name, "type": p.type.name} for p in self.players],
            economy=self.economy.to_config(),
            schedule=[c.to_config() for c in self.schedule],
        )

    # ---------------------------------------------------------------- setup helpers
    def _seat(self, players: Sequence[Mapping[str, Any]]) -> list[Player]:
        if isinstance(players, (str, bytes)) or not isinstance(players, Sequence) or not players:
            raise ValueError("a game needs at least one player")
        seated: list[Player] = []
        for i, spec in enumerate(players, start=1):
            if not isinstance(spec, Mapping):
                raise ValueError("each player must be a mapping with 'name' and 'type'")
            name, kind = spec.get("name"), spec.get("type")
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"player {i} needs a non-empty name")
            if kind not in PLAYER_TYPES:
                raise ValueError(
                    f"player {name!r} has unknown type {kind!r}; choose from {sorted(PLAYER_TYPES)}"
                )
            ptype = PLAYER_TYPES[str(kind)]
            beliefs = generate_beliefs(self.economy.p, ptype, self._rng)
            seated.append(Player(id=f"player-{i}", name=name, type=ptype, beliefs=beliefs))
        for w, state in enumerate(self.economy.states):
            if sum((p.type.endowment[w] for p in seated), Fraction(0)) <= 0:
                raise ValueError(
                    f"no player has any {state} endowment: its state price is undefined; add a "
                    "Cautious or Balanced player"
                )
        return seated

    def _round_economy(self, config: RoundConfig) -> Economy:
        base = self.economy.arrow_securities() if config.market == "arrow" else self.economy
        try:
            return base.with_assets(list(config.assets))
        except ValueError as exc:
            raise ValueError(f"round {config.index}: {exc}") from None

    def _emit(self, kind: str, **payload: Any) -> None:
        self.log.append({"type": kind, **payload})

    def _player(self, player_id: str) -> Player:
        player = self._by_id.get(player_id)
        if player is None:
            raise UnknownPlayerError(f"unknown player {player_id!r}")
        return player

    # ---------------------------------------------------------------- read-only views
    @property
    def is_over(self) -> bool:
        return self.phase is Phase.GAME_OVER

    @property
    def round_index(self) -> int | None:
        """1-based index of the current round (open or just settled), ``None`` before round 1."""
        return None if self._round is None else self._round.config.index

    @property
    def current_round(self) -> RoundConfig | None:
        return None if self._round is None else self._round.config

    @property
    def current_economy(self) -> Economy | None:
        return None if self._round is None else self._round.economy

    @property
    def current_D(self) -> tuple[Vector, ...]:
        if self._round is None:
            raise PhaseError("no round has been opened yet")
        return self._round.economy.D

    @property
    def current_quotes(self) -> Quotes | None:
        return None if self._round is None else self._round.quotes

    def standings(self) -> dict[str, float]:
        """Total score per player id (sum of round scores, in seating order)."""
        return {pid: math.fsum(scores) for pid, scores in self._totals.items()}

    # ---------------------------------------------------------------- transitions
    def open_round(self) -> Quotes:
        """LOBBY/SETTLED -> TRADING: post quotes (with the scheduled defect or override)."""
        if self.phase not in (Phase.LOBBY, Phase.SETTLED) or self._next >= len(self.schedule):
            raise PhaseError(f"cannot open a round in phase {self.phase.value}")
        config = self.schedule[self._next]
        economy = self._round_economy(config)
        quotes = post_quotes(
            economy, self._rng, defect=config.defect, override=config.quote_override
        )
        zero = tuple(Fraction(0) for _ in config.assets)
        self._round = _RoundState(
            config=config,
            economy=economy,
            quotes=quotes,
            positions={p.id: zero for p in self.players},
            penalties={p.id: Fraction(0) for p in self.players},
        )
        self._next += 1
        self.phase = Phase.TRADING
        self._emit(
            "round_started",
            round=config.index,
            market=config.market,
            assets=list(config.assets),
            states=list(economy.states),
            D=[_frac_list(row) for row in economy.D],
            position_cap=str(config.position_cap),
            bonus=str(config.bonus),
            penalty=str(config.penalty),
        )
        self._emit(
            "quotes_posted",
            round=config.index,
            bid=_frac_list(quotes.bid),
            ask=_frac_list(quotes.ask),
            mid=_frac_list(quotes.mid),
        )
        return quotes

    def close_trade_window(self) -> None:
        """TRADING -> CLOSED."""
        if self.phase is not Phase.TRADING or self._round is None:
            raise PhaseError(f"cannot close the trade window in phase {self.phase.value}")
        self.phase = Phase.CLOSED
        self._emit("trade_window_closed", round=self._round.config.index)

    def reveal_state(self) -> int:
        """CLOSED -> REVEALED: draw the state from the true probabilities ``p`` (exact, seeded).

        Draws one integer ``u`` uniformly in ``[0, L)`` with ``L`` the common denominator of ``p``
        and picks the state whose cumulative numerator interval contains ``u``.
        """
        if self.phase is not Phase.CLOSED or self._round is None:
            raise PhaseError(f"cannot reveal the state in phase {self.phase.value}")
        p = self.economy.p
        denominator = math.lcm(*(x.denominator for x in p))
        u = int(self._rng.integers(0, denominator))
        cumulative = 0
        state = len(p) - 1
        for w, x in enumerate(p):
            cumulative += x.numerator * (denominator // x.denominator)
            if u < cumulative:
                state = w
                break
        self._round.state = state
        self.phase = Phase.REVEALED
        self._emit(
            "state_revealed",
            round=self._round.config.index,
            state=state,
            state_name=self.economy.states[state],
        )
        return state

    def finish_round(self) -> RoundResult:
        """REVEALED -> SETTLED (or GAME_OVER after the last round): settle and score every player."""
        if self.phase is not Phase.REVEALED or self._round is None or self._round.state is None:
            raise PhaseError(f"cannot finish the round in phase {self.phase.value}")
        rnd, state = self._round, self._round.state
        settlements = {p.id: self._settle(p, rnd, state) for p in self.players}
        for pid, s in settlements.items():
            self._totals[pid].append(s.score)
        self._emit(
            "scores",
            round=rnd.config.index,
            state=state,
            players=[
                {
                    "player": pid,
                    "theta": _frac_list(s.theta),
                    "cost": str(s.cost),
                    "payoff": str(s.payoff),
                    "bonus": str(s.bonus),
                    "penalty": str(s.penalty),
                    "ce_final": _float_text(s.ce_final),
                    "ce_baseline": _float_text(s.ce_baseline),
                    "score": _float_text(s.score),
                    "expected_ce_gain_beliefs": _float_text(s.expected_ce_gain_beliefs),
                    "expected_ce_gain_true": _float_text(s.expected_ce_gain_true),
                }
                for pid, s in settlements.items()
            ],
        )
        if self._next >= len(self.schedule):
            self.phase = Phase.GAME_OVER
            self._emit(
                "game_over", standings={k: _float_text(v) for k, v in self.standings().items()}
            )
        else:
            self.phase = Phase.SETTLED
        return RoundResult(index=rnd.config.index, state=state, settlements=settlements)

    def _settle(self, player: Player, rnd: _RoundState, state: int) -> Settlement:
        """game-rules.md 6: score = CE(final, drawn state) - CE(no trade, drawn state) + bonus - penalty."""
        ptype = player.type
        theta = rnd.positions[player.id]
        D = rnd.economy.D
        cost = sum((m * t for m, t in zip(rnd.quotes.mid, theta, strict=True)), Fraction(0))
        payoffs = tuple(
            sum((d * t for d, t in zip(row, theta, strict=True)), Fraction(0)) for row in D
        )
        c0 = ptype.c0 - cost
        states = tuple(e + x for e, x in zip(ptype.endowment, payoffs, strict=True))
        bonus = rnd.config.bonus if rnd.winner == player.id else Fraction(0)
        penalty = rnd.penalties[player.id]
        ce_final = certainty_equivalent(c0, states[state], ptype.gamma, BETA_PLAY)
        ce_base = certainty_equivalent(ptype.c0, ptype.endowment[state], ptype.gamma, BETA_PLAY)
        gains = []
        for probs in (player.beliefs, self.economy.p):
            final = expected_certainty_equivalent(c0, states, probs, ptype.gamma, BETA_PLAY)
            base = expected_certainty_equivalent(
                ptype.c0, ptype.endowment, probs, ptype.gamma, BETA_PLAY
            )
            gains.append(final - base)
        return Settlement(
            theta=theta,
            cost=cost,
            payoff=payoffs[state],
            consumption_today=c0,
            consumption_state=states[state],
            bonus=bonus,
            penalty=penalty,
            ce_final=ce_final,
            ce_baseline=ce_base,
            score=ce_final - ce_base + float(bonus) - float(penalty),
            expected_ce_gain_beliefs=gains[0],
            expected_ce_gain_true=gains[1],
        )

    # ---------------------------------------------------------------- player actions
    def _parse_theta(self, theta: object, rnd: _RoundState) -> Vector:
        vector = to_vector(theta)
        if len(vector) != len(rnd.config.assets):
            raise ValueError(
                f"portfolio has {len(vector)} positions but {len(rnd.config.assets)} assets trade"
            )
        return vector

    def _round_for_action(self) -> _RoundState:
        if self._round is None or self.phase in (Phase.LOBBY, Phase.GAME_OVER):
            raise PhaseError(f"no round is open (phase {self.phase.value})")
        return self._round

    def submit_trade(self, player_id: str, theta: object) -> TradeResult:
        """Replace the player's position with ``theta`` if every rule holds (game-rules.md 3).

        Checks, all reported together: position limit ``|theta_i| <= cap``; cash budget
        ``s . theta <= e0``; consumption ``e_omega + (D theta)_omega >= 0`` in every state (zero allowed).
        A rejected trade leaves the previous position. Malformed input raises ``ValueError``.
        """
        player = self._player(player_id)
        rnd = self._round_for_action()
        vector = self._parse_theta(theta, rnd)
        if self.phase is not Phase.TRADING:
            result = TradeResult(False, "The trading window is closed.")
        else:
            reasons: list[str] = []
            cap = rnd.config.position_cap
            over = [rnd.config.assets[i] for i, t in enumerate(vector) if abs(t) > cap]
            if over:
                reasons.append(
                    f"position limit: |position| must be at most {cap} (exceeded for {', '.join(over)})"
                )
            cost = sum((m * t for m, t in zip(rnd.quotes.mid, vector, strict=True)), Fraction(0))
            if cost > player.type.c0:
                reasons.append(
                    f"budget: the portfolio costs {cost} but you have {player.type.c0} today"
                )
            for w, row in enumerate(rnd.economy.D):
                consumption = player.type.endowment[w] + sum(
                    (d * t for d, t in zip(row, vector, strict=True)), Fraction(0)
                )
                if consumption < 0:
                    reasons.append(f"consumption in {rnd.economy.states[w]} would be {consumption}")
            if reasons:
                result = TradeResult(False, "Trade rejected: " + "; ".join(reasons) + ".")
            else:
                rnd.positions[player.id] = vector
                result = TradeResult(True, None)
        self._emit(
            "trade_result",
            round=rnd.config.index,
            player=player.id,
            theta=_frac_list(vector),
            accepted=result.accepted,
            reason=result.reason,
        )
        return result

    def submit_claim(self, player_id: str, theta: object) -> ClaimResult:
        """Judge an arbitrage claim exactly at the posted prices (game-rules.md 3; ADR-012).

        Claims are not trades: no position cap and no effect on the position. First valid claim
        wins the bonus; an invalid claim costs the penalty; a later valid claim gets neither. After
        the window closes a claim is refused (not judged, not penalised).
        """
        player = self._player(player_id)
        rnd = self._round_for_action()
        vector = self._parse_theta(theta, rnd)
        zero = Fraction(0)
        if self.phase is not Phase.TRADING:
            result = ClaimResult(False, False, zero, zero, "The trading window is closed.", ())
        else:
            verdict = check_claim(
                rnd.economy.D, rnd.quotes.mid, vector, state_names=rnd.economy.states
            )
            if verdict.valid:
                if rnd.winner is None:
                    rnd.winner = player.id
                    result = ClaimResult(True, True, rnd.config.bonus, zero, None, ())
                else:
                    result = ClaimResult(
                        True, False, zero, zero, "Valid, but another player claimed first.", ()
                    )
            else:
                rnd.penalties[player.id] += rnd.config.penalty
                result = ClaimResult(
                    False,
                    False,
                    zero,
                    rnd.config.penalty,
                    verdict.reason,
                    verdict.failed_conditions,
                )
        self._emit(
            "claim_result",
            round=rnd.config.index,
            player=player.id,
            theta=_frac_list(vector),
            valid=result.valid,
            winner=result.winner,
            bonus=str(result.bonus),
            penalty=str(result.penalty),
            reason=result.reason,
            failed_conditions=list(result.failed_conditions),
        )
        return result

    # ---------------------------------------------------------------- replay
    @classmethod
    def replay(cls, log: Sequence[Mapping[str, Any]]) -> Game:
        """Rebuild a game from its log by re-running the recorded actions from the seed.

        The first event must be ``game_created``. Every later event is re-executed (rounds opened,
        trades and claims submitted, window closed, state revealed, round finished); derived events
        (``quotes_posted``, ``game_over``) are regenerated. The rebuilt log must equal the input
        exactly, so any tampering (e.g. an edited state draw) raises ``ValueError``.
        """
        if not log or log[0].get("type") != "game_created":
            raise ValueError("a replayable log starts with a game_created event")
        head = log[0]
        try:
            game = cls(
                seed=head["seed"],
                players=[{"name": p["name"], "type": p["type"]} for p in head["players"]],
                schedule=[RoundConfig.from_config(c) for c in head["schedule"]],
                economy=load_economy(head["economy"]),
                hint_level=head["hint_level"],
            )
        except (KeyError, TypeError) as exc:
            raise ValueError(f"malformed game_created event: {exc}") from None
        for i, event in enumerate(log[1:], start=1):
            kind = event.get("type")
            try:
                if kind == "round_started":
                    game.open_round()
                elif kind == "trade_result":
                    game.submit_trade(event["player"], event["theta"])
                elif kind == "claim_result":
                    game.submit_claim(event["player"], event["theta"])
                elif kind == "trade_window_closed":
                    game.close_trade_window()
                elif kind == "state_revealed":
                    game.reveal_state()
                elif kind == "scores":
                    game.finish_round()
                elif kind not in ("quotes_posted", "game_over"):
                    raise ValueError(f"unknown event type {kind!r}")
            except (KeyError, PhaseError) as exc:
                raise ValueError(f"log event {i} ({kind}) cannot be replayed: {exc}") from None
        if game.log != [dict(e) for e in log]:
            first = next(
                (i for i, (a, b) in enumerate(zip(game.log, log, strict=False)) if a != dict(b)),
                min(len(game.log), len(log)),
            )
            raise ValueError(f"replay diverges from the log at event {first}")
        return game
