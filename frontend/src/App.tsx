import { useEffect, useState } from "react";
import { QuoteBoard } from "./components/QuoteBoard";
import { RoundStatus } from "./components/RoundStatus";
import { TradeTicket } from "./components/TradeTicket";
import { api, ApiFailure } from "./services/api";
import type { RoundView } from "./types/market";

/** Game and player ids come from the URL: /?game=...&player=... (the lobby screen is a later slice). */
export default function App() {
  const params = new URLSearchParams(location.search);
  const gameId = params.get("game");
  const playerId = params.get("player");
  const [round, setRound] = useState<RoundView | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!gameId || !playerId) return;
    const load = () => api.round(gameId, playerId).then((r) => { setRound(r); setError(null); })
      .catch((e) => setError(e instanceof ApiFailure ? e.message : "Something went wrong."));
    void load();
    const ws = new WebSocket(api.liveUrl(gameId, playerId));
    ws.onmessage = () => void load(); // any server message means the round changed
    return () => ws.close();
  }, [gameId, playerId]);

  if (!gameId || !playerId) return <p>Open this page with ?game=…&amp;player=… in the address.</p>;
  if (error) return <p role="alert">{error}</p>;
  if (!round) return <p role="status">Loading…</p>;
  return (
    <main>
      <RoundStatus round={round} />
      <QuoteBoard round={round} />
      <TradeTicket key={round.index} gameId={gameId} playerId={playerId} round={round} />
    </main>
  );
}
