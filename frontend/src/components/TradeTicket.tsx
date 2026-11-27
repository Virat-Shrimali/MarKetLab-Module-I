import { useState } from "react";
import { api, ApiFailure } from "../services/api";
import type { ClaimResult, RoundView, TradeResult } from "../types/market";
import { LivePreview } from "./LivePreview";

export function TradeTicket({
  gameId,
  playerId,
  round,
  onTraded,
}: {
  gameId: string;
  playerId: string;
  round: RoundView;
  /** Called after the server accepts a trade (the position changed). */
  onTraded?: () => void;
}) {
  const [input, setInput] = useState<string[]>(() => round.assets.map(() => ""));
  const [message, setMessage] = useState<string | null>(null);
  const [claim, setClaim] = useState<ClaimResult | null>(null);
  const [trade, setTrade] = useState<TradeResult | null>(null);

  const theta = input.map((s) => (s.trim() === "" ? "0" : s.trim()));
  const run = async <T,>(fn: () => Promise<T>, done: (r: T) => void) => {
    setMessage(null);
    try { done(await fn()); } catch (e) { setMessage(e instanceof ApiFailure ? e.message : "Something went wrong."); }
  };

  return (
    <form onSubmit={(e) => e.preventDefault()} aria-label="Trade ticket">
      {round.assets.map((a, n) => (
        <label key={a}>
          {a}
          <input inputMode="decimal" value={input[n]} onChange={(e) => setInput(input.map((v, i) => (i === n ? e.target.value : v)))} />
        </label>
      ))}
      <LivePreview round={round} input={input} />
      <button
        onClick={() =>
          run(
            () => api.trade(gameId, playerId, theta),
            (r) => {
              setTrade(r);
              if (r.accepted) onTraded?.();
            },
          )
        }
      >
        Submit trade
      </button>
      <button onClick={() => run(() => api.claim(gameId, playerId, theta), setClaim)}>Claim arbitrage</button>
      {message && <p role="alert">{message}</p>}
      {trade && <p role="status">{trade.accepted ? "Trade accepted." : trade.reason}</p>}
      {claim && <p role="status">{claim.valid ? (claim.winner ? "You were first: bonus awarded." : "Valid, but someone was first.") : claim.reason}</p>}
    </form>
  );
}
