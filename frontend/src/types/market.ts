/** Wire types, mirroring docs/api-contract.md. All numbers are exact fraction strings such as "24/25". */
export type Frac = string;

export interface RoundView {
  index: number;
  phase: "trading";
  market: "arrow" | "real" | "incomplete";
  assets: string[];
  states: string[];
  D: Frac[][]; // rows = states, columns = assets
  quotes: { mid: Frac[]; bid: Frac[] | null; ask: Frac[] | null };
  endowment: { c0: Frac; states: Frac[] };
  implied_psi?: Frac[]; // only at the "practice" hint level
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
