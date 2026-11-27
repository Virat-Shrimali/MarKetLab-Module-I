import { useState } from "react";
import { api, ApiFailure } from "../services/api";
import type { RoundPhase } from "../types/market";

/** The game creator's clock control: POST /games/{id}/host/advance (the server owns the clock).
 * waiting -> opens round 1; trading -> closes the window, draws the state, scores; settled -> opens
 * the next round, or after the last round reports game over. */
export function HostControls({
  gameId,
  phase,
  roundIndex,
  totalRounds,
  onAdvanced,
}: {
  gameId: string;
  phase: RoundPhase | "waiting";
  roundIndex: number | null;
  totalRounds: number | null;
  onAdvanced: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (phase === "game_over") return null;

  const last = roundIndex !== null && totalRounds !== null && roundIndex >= totalRounds;
  const label =
    phase === "waiting"
      ? "Start round 1"
      : phase === "trading"
        ? `Close round ${roundIndex ?? ""} and draw the state`
        : last
          ? "Finish game"
          : `Start round ${(roundIndex ?? 0) + 1}`;

  const advance = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.advance(gameId);
      onAdvanced();
    } catch (e) {
      setError(e instanceof ApiFailure ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="toolbar" aria-label="Host controls">
      <span className="badge">Host</span>
      <button type="button" className="primary" disabled={busy} onClick={() => void advance()}>
        {busy ? "Working…" : label}
      </button>
      {error && <span role="alert">{error}</span>}
    </div>
  );
}
