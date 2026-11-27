/** Wire types, mirroring docs/api-contract.md. All numbers are exact fraction strings such as "24/25". */
export type Frac = string;

export interface RoundView {
  index: number;
  phase: RoundPhase; // the API also reports "settled" and "game_over"
  market: "arrow" | "real" | "incomplete";
  assets: string[];
  states: string[];
  D: Frac[][]; // rows = states, columns = assets
  quotes: { mid: Frac[]; bid: Frac[] | null; ask: Frac[] | null };
  endowment: { c0: Frac; states: Frac[] };
  implied_psi?: Frac[] | null; // practice: always; standard/hard: once settled; null if not unique
  complete?: boolean; // completeness badge (hidden at the "hard" hint level)
  position_cap?: Frac;
  bonus?: Frac;
  penalty?: Frac;
}

export interface TradeResult { accepted: boolean; reason: string | null }

export interface ClaimResult {
  valid: boolean;
  winner: boolean;
  bonus: Frac;
  penalty: Frac;
  reason: string | null;
  failed_conditions: string[];
}

export interface ApiError { detail: string }

/* ---------------------------------------------------------------- lobby, host, log (frontend v1) */
export type RoundPhase = "trading" | "settled" | "game_over";
export type PlayerType = "cautious" | "balanced" | "aggressive" | "log";
export type HintLevel = "practice" | "standard" | "hard";

export interface CreateGameRequest {
  seed: number;
  players: { name: string; type: PlayerType }[];
  hint_level: HintLevel;
}

export interface CreatedGame {
  id: string;
  players: { id: string; name: string; type: PlayerType }[];
}

export interface AdvanceResult {
  phase: RoundPhase;
  round: number | null;
}

/** One event of the replayable game log. Exact numbers are fraction strings; certainty
 * equivalents are the decimal text of a float (they are irrational). */
export type LogEvent = { type: string } & Record<string, unknown>;

export interface GameLog {
  seed: number;
  players: { id: string; log_id: string; name: string }[];
  events: LogEvent[];
}
