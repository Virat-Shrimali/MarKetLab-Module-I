import { useCallback, useEffect, useState } from "react";
import { Endowment } from "./components/Endowment";
import { Lobby } from "./components/Lobby";
import { QuoteBoard } from "./components/QuoteBoard";
import { RoundStatus } from "./components/RoundStatus";
import { TradeTicket } from "./components/TradeTicket";
import { api, ApiFailure } from "./services/api";
import { lastAcceptedTheta, ownLogId } from "./services/log";
import type { GameLog, RoundView } from "./types/market";

/** Game and player ids come from the URL: /?game=...&player=... (no game: the lobby). */
export default function App() {
  const params = new URLSearchParams(location.search);
  const gameId = params.get("game");
  const playerId = params.get("player");
  const [round, setRound] = useState<RoundView | null>(null);
  const [log, setLog] = useState<GameLog | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(() => {
    if (!gameId || !playerId) return;
    void Promise.all([api.round(gameId, playerId), api.log(gameId)])
      .then(([r, l]) => {
        setRound(r);
        setLog(l);
        setError(null);
      })
      .catch((e) => setError(e instanceof ApiFailure ? e.message : "Something went wrong."));
  }, [gameId, playerId]);

  useEffect(() => {
    if (!gameId || !playerId) return;
    refresh();
    const ws = new WebSocket(api.liveUrl(gameId, playerId));
    ws.onmessage = () => refresh(); // any server message means the round changed
    return () => ws.close();
  }, [gameId, playerId, refresh]);

  if (!gameId || !playerId) return <Lobby />;
  if (error) return <p role="alert">{error}</p>;
  if (!round) return <p role="status">Loading…</p>;

  const logId = log ? ownLogId(log, playerId) : null;
  const theta = log && logId ? lastAcceptedTheta(log, logId, round.index) : null;
  return (
    <main>
      <RoundStatus round={round} />
      <div className="grid">
        <div className="stack">
          <div className="table-wrap">
            <QuoteBoard round={round} />
          </div>
          <Endowment round={round} theta={theta} />
        </div>
        <TradeTicket key={round.index} gameId={gameId} playerId={playerId} round={round} onTraded={refresh} />
      </div>
    </main>
  );
}
