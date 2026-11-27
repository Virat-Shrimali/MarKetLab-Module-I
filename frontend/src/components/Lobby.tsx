import { useState } from "react";
import { api, ApiFailure } from "../services/api";
import type { HintLevel, PlayerType } from "../types/market";

/** Player types from docs/game-rules.md 2.1 (display only; the server owns the real table). */
const TYPES: { value: PlayerType; label: string; detail: string; soloOk: boolean }[] = [
  { value: "cautious", label: "Cautious", detail: "γ = 4 · endowment 2; 1, 1, 1, 1", soloOk: true },
  { value: "balanced", label: "Balanced", detail: "γ = 2 · endowment 2; 1.5, 1, 0.8, 0.5", soloOk: true },
  { value: "aggressive", label: "Aggressive", detail: "γ = 0.5 · endowment 2; 3, 1, 0.3, 0", soloOk: false },
  { value: "log", label: "Log", detail: "γ = 1 · endowment 2; 1, 2, 1, 0", soloOk: false },
];

const HINTS: { value: HintLevel; label: string }[] = [
  { value: "practice", label: "Practice: implied state prices shown from the start" },
  { value: "standard", label: "Standard: implied state prices after each round" },
  { value: "hard", label: "Hard: as standard, no completeness badge" },
];

/** A random non-negative 32-bit seed. Only the game's starting point: all in-game randomness
 * comes from the server's seeded generator, and the seed is shown so the game can be replayed. */
function randomSeed(): number {
  return crypto.getRandomValues(new Uint32Array(1))[0] ?? 0;
}

/** Create a single-player game, then open it as its host. */
export function Lobby() {
  const [seed, setSeed] = useState("");
  const [name, setName] = useState("");
  const [type, setType] = useState<PlayerType>("cautious");
  const [hint, setHint] = useState<HintLevel>("standard");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const create = async () => {
    setError(null);
    const trimmed = seed.trim();
    if (trimmed !== "" && !/^\d+$/.test(trimmed)) {
      setError("The seed must be a whole number of zero or more, or left empty.");
      return;
    }
    if (name.trim() === "") {
      setError("Enter a player name.");
      return;
    }
    const chosenSeed = trimmed === "" ? randomSeed() : Number(trimmed);
    setBusy(true);
    try {
      const game = await api.createGame({
        seed: chosenSeed,
        players: [{ name: name.trim(), type }],
        hint_level: hint,
      });
      const player = game.players[0];
      if (!player) throw new ApiFailure(0, "The server did not return a player id.");
      const query = new URLSearchParams({ game: game.id, player: player.id, host: "1" });
      location.assign(`/?${query.toString()}`);
    } catch (e) {
      setError(e instanceof ApiFailure ? e.message : "Something went wrong.");
      setBusy(false);
    }
  };

  const selected = TYPES.find((t) => t.value === type);

  return (
    <section className="panel" aria-label="Create a game">
      <h1>MarketLab · Module 1</h1>
      <p className="muted">
        Trade Arrow–Debreu securities and real assets across 12 rounds, and claim the bonus when a quote admits an
        arbitrage.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void create();
        }}
      >
        <label>
          Player name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={40} autoFocus />
        </label>
        <label>
          Player type
          <select value={type} onChange={(e) => setType(e.target.value as PlayerType)}>
            {TYPES.map((t) => (
              <option key={t.value} value={t.value} disabled={!t.soloOk}>
                {t.label}
                {t.soloOk ? "" : " (multi-player only)"}
              </option>
            ))}
          </select>
        </label>
        <label>
          Hint level
          <select value={hint} onChange={(e) => setHint(e.target.value as HintLevel)} style={{ width: "22rem" }}>
            {HINTS.map((h) => (
              <option key={h.value} value={h.value}>
                {h.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Seed (optional)
          <input
            type="number"
            min={0}
            step={1}
            inputMode="numeric"
            placeholder="random"
            value={seed}
            onChange={(e) => setSeed(e.target.value)}
          />
        </label>
        <button type="submit" className="primary" disabled={busy}>
          {busy ? "Creating…" : "Create game"}
        </button>
      </form>
      {selected && <p className="note">{selected.detail}</p>}
      <p className="note">
        Aggressive and Log players have no Crisis endowment, so a game needs another player who does; they become
        available with multi-player games.
      </p>
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
