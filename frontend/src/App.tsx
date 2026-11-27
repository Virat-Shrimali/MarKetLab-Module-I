import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Endowment } from "./components/Endowment";
import { HostControls } from "./components/HostControls";
import { Lobby } from "./components/Lobby";
import { QuoteBoard } from "./components/QuoteBoard";
import { RoundResult } from "./components/RoundResult";
import { RoundStatus } from "./components/RoundStatus";
import { TradeTicket } from "./components/TradeTicket";
import { api, ApiFailure } from "./services/api";
import { lastAcceptedTheta, ownLogId, playerName, roundOutcome, totalRounds } from "./services/log";
import type { GameLog, RoundView } from "./types/market";

// recharts is only needed at game over: load that screen (and the chart library) on demand.
const GameOver = lazy(() => import("./components/GameOver").then((m) => ({ default: m.GameOver })));

/** What the server says right now: no round yet (GET /round answers 409), or a round in a phase. */
type View = { kind: "loading" } | { kind: "waiting" } | { kind: "round"; round: RoundView };

const PHASE_LABEL = { waiting: "waiting", trading: "trading", settled: "settled", game_over: "game over" } as const;

/** Game and player ids come from the URL: /?game=...&player=...[&host=1] (no game: the lobby). */
export default function App() {
  const params = new URLSearchParams(location.search);
  const gameId = params.get("game");
  const playerId = params.get("player");
  const isHost = params.get("host") === "1";
  const [view, setView] = useState<View>({ kind: "loading" });
  const [log, setLog] = useState<GameLog | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(() => {
    if (!gameId || !playerId) return;
    const round = api.round(gameId, playerId).then(
      (r): View => ({ kind: "round", round: r }),
      (e: unknown): View => {
        if (e instanceof ApiFailure && e.status === 409) return { kind: "waiting" }; // between rounds
        throw e;
      },
    );
    void Promise.all([round, api.log(gameId)])
      .then(([v, l]) => {
        setView(v);
        setLog(l);
        setError(null);
      })
      .catch((e) => setError(e instanceof ApiFailure ? e.message : "Something went wrong."));
  }, [gameId, playerId]);

  useEffect(() => {
    if (!gameId || !playerId) return;
    refresh();
    const ws = new WebSocket(api.liveUrl(gameId, playerId));
    ws.onmessage = () => refresh(); // round started, quotes, claims, state revealed, scores, game over
    return () => ws.close();
  }, [gameId, playerId, refresh]);

  if (!gameId || !playerId) return <Lobby />;
  if (error && view.kind === "loading") return <p role="alert">{error}</p>;
  if (view.kind === "loading") return <p role="status">Loading…</p>;

  const logId = log ? ownLogId(log, playerId) : null;
  const total = log ? totalRounds(log) : null;
  const round = view.kind === "round" ? view.round : null;
  const phase = round ? round.phase : "waiting";

  return (
    <>
      <header className="app-header">
        <h1>MarketLab · Module 1</h1>
        <div className="meta">
          {log && logId && <span>{playerName(log, logId)} · </span>}
          Game <code>{gameId}</code>
          {log && (
            <span>
              {" "}
              · seed <code>{log.seed}</code>
            </span>
          )}
          {round && total !== null && (
            <span>
              {" "}
              · round {round.index} of {total}
            </span>
          )}{" "}
          · <span className="badge">{PHASE_LABEL[phase]}</span>
        </div>
      </header>

      {isHost && (
        <HostControls
          gameId={gameId}
          phase={phase}
          roundIndex={round?.index ?? null}
          totalRounds={total}
          onAdvanced={refresh}
        />
      )}
      {error && <p role="alert">{error}</p>}

      {!round && (
        <p className="waiting" role="status">
          Waiting for the round to start…
          {isHost && <span className="note"> (press “Start round 1” above)</span>}
        </p>
      )}

      {round && round.phase === "trading" && (
        <main>
          <RoundStatus round={round} />
          <div className="grid">
            <div className="stack">
              <div className="table-wrap">
                <QuoteBoard round={round} />
              </div>
              <Endowment round={round} theta={log && logId ? lastAcceptedTheta(log, logId, round.index) : null} />
            </div>
            <TradeTicket key={round.index} gameId={gameId} playerId={playerId} round={round} onTraded={refresh} />
          </div>
        </main>
      )}

      {round && round.phase === "settled" && (
        <main>
          <RoundStatus round={round} />
          <RoundResult
            round={round}
            outcome={log && logId ? roundOutcome(log, logId, round.index) : null}
            waitingText={
              total !== null && round.index >= total
                ? "Last round settled. Waiting for the host to finish the game…"
                : "Waiting for the next round…"
            }
          />
        </main>
      )}

      {round && round.phase === "game_over" && log && (
        <Suspense fallback={<p role="status">Loading the debrief…</p>}>
          <GameOver log={log} logId={logId} />
        </Suspense>
      )}
    </>
  );
}
