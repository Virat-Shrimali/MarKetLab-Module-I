"""HTTP and WebSocket API for MarketLab Module 1 (translation layer only).

Contract: ``tests/integration/test_api.py`` and ``docs/api-contract.md``. All finance and game rules
live in ``marketlab_core`` and ``server.rounds``; this module validates requests, maps them to
:class:`server.rounds.Game` calls, and serialises results. Numbers on the wire are exact fraction
strings (certainty-equivalent scores: the decimal text of their float value). Errors are
``{"detail": "<plain-language sentence>"}``, never a stack trace.

Games live in an in-memory :class:`GameStore` owned by the app (``app.state.store``); the replayable
JSON log is each game's source of truth. Player ids returned by the API are random tokens mapped to
the game's deterministic internal ids (which appear in the log), so logs of same-seed games compare
equal while API ids are not guessable. There is no authentication beyond the player id (Module 1).
"""

from __future__ import annotations

import asyncio
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from fastapi import FastAPI, Query, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StrictFloat, StrictInt, StrictStr

from marketlab_core.pricing import IncompleteMarketError, is_complete, state_prices
from server.rounds import (
    Game,
    Phase,
    PhaseError,
    Player,
    RoundConfig,
    RoundResult,
    UnknownPlayerError,
)

__all__ = ["GameStore", "app", "create_app"]

Message = dict[str, Any]


# ------------------------------------------------------------------------------------- errors
class ApiError(Exception):
    """An error with an HTTP status and a plain-language message."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


# ------------------------------------------------------------------------------------- request bodies
class PlayerIn(BaseModel):
    name: StrictStr
    type: StrictStr


class CreateGameIn(BaseModel):
    seed: StrictInt
    players: list[PlayerIn]
    hint_level: StrictStr = "standard"
    schedule: list[dict[str, Any]] | None = None


class ActionIn(BaseModel):
    """Trade or claim. Extra fields (e.g. a client-supplied cost or verdict) are ignored."""

    player_id: StrictStr
    theta: list[StrictStr | StrictInt | StrictFloat]


# ------------------------------------------------------------------------------------- live updates
@dataclass
class _Subscriber:
    player_id: str  # internal id
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[Message]


@dataclass
class GameSession:
    """One game plus its API bookkeeping (id mapping, live subscribers, reported phase)."""

    game: Game
    api_ids: dict[str, str]  # api id -> internal id
    internal_ids: dict[str, str]  # internal id -> api id
    lock: threading.Lock = field(default_factory=threading.Lock)
    subscribers: list[_Subscriber] = field(default_factory=list)
    game_over_reported: bool = False

    def player(self, api_id: str) -> Player:
        internal = self.api_ids.get(api_id)
        if internal is None:
            raise ApiError(404, "That player is not part of this game.")
        return next(p for p in self.game.players if p.id == internal)

    def api_phase(self) -> str:
        """Phase as the API reports it: the last round shows ``settled`` until the host advances once
        more, then ``game_over``."""
        phase = self.game.phase
        if phase is Phase.GAME_OVER:
            return "game_over" if self.game_over_reported else "settled"
        return str(phase.value)

    def publish(self, build: Callable[[str], Message | None], only: str | None = None) -> None:
        """Send a per-player message to live subscribers (thread-safe across event loops)."""
        for sub in list(self.subscribers):
            if only is not None and sub.player_id != only:
                continue
            message = build(sub.player_id)
            if message is None:
                continue
            try:
                sub.loop.call_soon_threadsafe(sub.queue.put_nowait, message)
            except RuntimeError:  # the subscriber's loop has closed
                self.subscribers.remove(sub)


class GameStore:
    """In-memory games keyed by a random game id."""

    def __init__(self) -> None:
        self._games: dict[str, GameSession] = {}
        self._lock = threading.Lock()

    def create(self, game: Game) -> tuple[str, GameSession]:
        api_ids = {secrets.token_urlsafe(9): p.id for p in game.players}
        session = GameSession(
            game=game, api_ids=api_ids, internal_ids={v: k for k, v in api_ids.items()}
        )
        with self._lock:
            game_id = secrets.token_urlsafe(9)
            self._games[game_id] = session
        return game_id, session

    def get(self, game_id: str) -> GameSession:
        session = self._games.get(game_id)
        if session is None:
            raise ApiError(404, f"There is no game with id {game_id!r}.")
        return session


# ------------------------------------------------------------------------------------- payloads
def _fracs(xs: Any) -> list[str]:
    return [str(Fraction(x)) for x in xs]


def _round_started(session: GameSession, player_id: str) -> Message | None:
    game, rnd = session.game, session.game.current_round
    economy = game.current_economy
    if rnd is None or economy is None:
        return None
    ptype = next(p for p in game.players if p.id == player_id).type
    return {
        "type": "round_started",
        "index": rnd.index,
        "market": rnd.market,
        "assets": list(rnd.assets),
        "states": list(economy.states),
        "D": [_fracs(row) for row in economy.D],
        "endowment": {"c0": str(ptype.c0), "states": _fracs(ptype.endowment)},
        "position_cap": str(rnd.position_cap),
        "bonus": str(rnd.bonus),
        "penalty": str(rnd.penalty),
    }


def _quotes_posted(session: GameSession, _player_id: str) -> Message | None:
    rnd, quotes = session.game.current_round, session.game.current_quotes
    if rnd is None or quotes is None:
        return None
    return {
        "type": "quotes_posted",
        "index": rnd.index,
        "mid": _fracs(quotes.mid),
        "bid": _fracs(quotes.bid),
        "ask": _fracs(quotes.ask),
    }


def _standings(session: GameSession) -> list[dict[str, str]]:
    totals = session.game.standings()
    return [{"name": p.name, "total": repr(totals[p.id])} for p in session.game.players]


def _round_view(session: GameSession, player: Player) -> Message:
    """``GET /round`` payload for one player: shared round data plus only that player's own data."""
    game = session.game
    started = _round_started(session, player.id)
    quotes = _quotes_posted(session, player.id)
    economy = game.current_economy
    if started is None or quotes is None or economy is None:
        raise ApiError(
            409, "No round has been opened yet. Wait for the host to start the first round."
        )
    phase = session.api_phase()
    view: Message = {
        "index": started["index"],
        "phase": phase,
        "market": started["market"],
        "assets": started["assets"],
        "states": started["states"],
        "D": started["D"],
        "quotes": {"mid": quotes["mid"], "bid": quotes["bid"], "ask": quotes["ask"]},
        "endowment": started["endowment"],
        "position_cap": started["position_cap"],
        "bonus": started["bonus"],
        "penalty": started["penalty"],
    }
    # game-rules.md 5: practice shows implied state prices from the start; standard and hard show
    # them once the round is settled (the verdict); hard also hides the completeness badge.
    if game.hint_level != "hard":
        view["complete"] = is_complete(economy.D)
    if game.hint_level == "practice" or phase in ("settled", "game_over"):
        try:
            psi = state_prices(economy.D, [Fraction(m) for m in quotes["mid"]])
        except IncompleteMarketError:
            psi = None
        view["implied_psi"] = None if psi is None else _fracs(psi)
    return view


def _score_message(session: GameSession, result: RoundResult, player_id: str) -> Message:
    s = result.settlements[player_id]
    return {
        "type": "scores",
        "index": result.index,
        "state": result.state,
        "you": {
            "payoff": str(s.payoff),
            "bonus": str(s.bonus),
            "penalty": str(s.penalty),
            "ce_final": repr(s.ce_final),
            "ce_baseline": repr(s.ce_baseline),
            "score": repr(s.score),
            "expected_ce_gain_beliefs": repr(s.expected_ce_gain_beliefs),
            "expected_ce_gain_true": repr(s.expected_ce_gain_true),
        },
        "standings": _standings(session),
    }


# ------------------------------------------------------------------------------------- app
def create_app() -> FastAPI:
    """Build the FastAPI app with its own empty :class:`GameStore`."""
    application = FastAPI(title="MarketLab Module 1")
    store = GameStore()
    application.state.store = store

    @application.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": exc.detail})

    @application.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        problems = []
        for err in exc.errors():
            where = ".".join(str(p) for p in err.get("loc", ()) if p != "body") or "request"
            problems.append(f"{where}: {err.get('msg', 'invalid value')}")
        return JSONResponse(
            status_code=422, content={"detail": "Invalid request. " + "; ".join(problems) + "."}
        )

    def run(action: Callable[[], Any]) -> Any:
        """Map game errors to plain-language HTTP errors."""
        try:
            return action()
        except ApiError:
            raise
        except UnknownPlayerError:
            raise ApiError(404, "That player is not part of this game.") from None
        except PhaseError as exc:
            raise ApiError(409, f"Not possible right now: {exc}.") from None
        except (ValueError, TypeError, ZeroDivisionError) as exc:
            raise ApiError(400, f"Invalid input: {exc}") from None

    @application.post("/games", status_code=201)
    async def create_game(body: CreateGameIn) -> Message:
        def build() -> Game:
            schedule = (
                None
                if body.schedule is None
                else [RoundConfig.from_config(c) for c in body.schedule]
            )
            return Game(
                seed=body.seed,
                players=[{"name": p.name, "type": p.type} for p in body.players],
                schedule=schedule,
                hint_level=body.hint_level,
            )

        game: Game = run(build)
        game_id, session = store.create(game)
        return {
            "id": game_id,
            "players": [
                {"id": session.internal_ids[p.id], "name": p.name, "type": p.type.name}
                for p in game.players
            ],
        }

    @application.post("/games/{game_id}/host/advance")
    async def advance(game_id: str) -> Message:
        session = store.get(game_id)
        with session.lock:
            game = session.game
            if game.phase in (Phase.LOBBY, Phase.SETTLED):
                run(game.open_round)
                session.publish(lambda pid: _round_started(session, pid))
                session.publish(lambda pid: _quotes_posted(session, pid))
            elif game.phase is Phase.TRADING:

                def settle() -> RoundResult:
                    game.close_trade_window()
                    game.reveal_state()
                    return game.finish_round()

                result: RoundResult = run(settle)
                session.publish(
                    lambda _pid: {
                        "type": "state_revealed",
                        "index": result.index,
                        "state": result.state,
                        "state_name": game.economy.states[result.state],
                    }
                )
                session.publish(lambda pid: _score_message(session, result, pid))
            elif game.phase is Phase.GAME_OVER and not session.game_over_reported:
                session.game_over_reported = True
                session.publish(
                    lambda _pid: {"type": "game_over", "standings": _standings(session)}
                )
            else:
                raise ApiError(409, "The game is over; there is nothing left to advance.")
            return {"phase": session.api_phase(), "round": game.round_index}

    @application.get("/games/{game_id}/round")
    async def get_round(game_id: str, player_id: str = Query(...)) -> Message:
        session = store.get(game_id)
        with session.lock:
            player = session.player(player_id)
            result: Message = run(lambda: _round_view(session, player))
            return result

    @application.post("/games/{game_id}/trade")
    async def trade(game_id: str, body: ActionIn) -> Message:
        session = store.get(game_id)
        with session.lock:
            player = session.player(body.player_id)
            result = run(lambda: session.game.submit_trade(player.id, body.theta))
            return {"accepted": result.accepted, "reason": result.reason}

    @application.post("/games/{game_id}/arbitrage-claim")
    async def arbitrage_claim(game_id: str, body: ActionIn) -> Message:
        session = store.get(game_id)
        with session.lock:
            player = session.player(body.player_id)
            result = run(lambda: session.game.submit_claim(player.id, body.theta))
            payload = {
                "valid": result.valid,
                "winner": result.winner,
                "bonus": str(result.bonus),
                "penalty": str(result.penalty),
                "reason": result.reason,
                "failed_conditions": list(result.failed_conditions),
            }
            index = session.game.round_index
            if result.winner:  # build document 8.2: the winner and bonus go to everyone
                winner_message = {
                    "type": "claim_result",
                    "index": index,
                    "winner": body.player_id,
                    "winner_name": player.name,
                    "bonus": str(result.bonus),
                }
                session.publish(lambda _pid: winner_message)
            else:  # a rejection (or a late valid claim) goes only to the claimant
                session.publish(
                    lambda _pid: {"type": "claim_result", "index": index, **payload}, only=player.id
                )
            return payload

    @application.get("/games/{game_id}/log")
    async def get_log(game_id: str) -> Message:
        session = store.get(game_id)
        with session.lock:
            return {
                "seed": session.game.seed,
                "players": [
                    {"id": session.internal_ids[p.id], "log_id": p.id, "name": p.name}
                    for p in session.game.players
                ],
                "events": [dict(e) for e in session.game.log],
            }

    @application.websocket("/games/{game_id}/live")
    async def live(websocket: WebSocket, game_id: str, player_id: str = "") -> None:
        try:
            session = store.get(game_id)
            player = session.player(player_id)
        except ApiError:
            await websocket.close(code=4404)  # refused before accepting
            return
        await websocket.accept()
        queue: asyncio.Queue[Message] = asyncio.Queue()
        subscriber = _Subscriber(player.id, asyncio.get_running_loop(), queue)
        with session.lock:
            snapshot = []
            if session.game.current_round is not None and session.api_phase() == "trading":
                snapshot = [_round_started(session, player.id), _quotes_posted(session, player.id)]
            session.subscribers.append(subscriber)
        for message in snapshot:
            if message is not None:
                await websocket.send_json(message)
        receiver: asyncio.Task[Any] = asyncio.create_task(websocket.receive())
        try:
            while True:  # ends when the client disconnects
                getter: asyncio.Task[Message] = asyncio.create_task(queue.get())
                done, _ = await asyncio.wait(
                    {getter, receiver}, return_when=asyncio.FIRST_COMPLETED
                )
                if getter in done:
                    await websocket.send_json(getter.result())
                else:
                    getter.cancel()
                if receiver in done:
                    if receiver.result().get("type") == "websocket.disconnect":
                        break
                    receiver = asyncio.create_task(
                        websocket.receive()
                    )  # client messages are ignored
        finally:
            receiver.cancel()
            with session.lock:
                if subscriber in session.subscribers:
                    session.subscribers.remove(subscriber)

    return application


app = create_app()
