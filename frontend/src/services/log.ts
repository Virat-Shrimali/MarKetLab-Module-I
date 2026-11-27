import type { Frac, GameLog, LogEvent } from "../types/market";

/** Read-only helpers over the replayable game log (GET /games/{id}/log). The log uses the game's
 * internal player ids ("player-1"...); `players` maps the API id to that log id. */

const str = (x: unknown): string | null => (typeof x === "string" ? x : null);
const num = (x: unknown): number | null => (typeof x === "number" ? x : null);
const strs = (x: unknown): string[] | null =>
  Array.isArray(x) && x.every((v) => typeof v === "string") ? (x as string[]) : null;

const ofType = (log: GameLog, type: string): LogEvent[] => log.events.filter((e) => e.type === type);

export function ownLogId(log: GameLog, playerId: string): string | null {
  return log.players.find((p) => p.id === playerId)?.log_id ?? null;
}

export function playerName(log: GameLog, logId: string): string {
  return log.players.find((p) => p.log_id === logId)?.name ?? logId;
}

/** The player's final position in a round: the last accepted trade (trades replace). */
export function lastAcceptedTheta(log: GameLog, logId: string, round: number): Frac[] | null {
  let theta: Frac[] | null = null;
  for (const e of ofType(log, "trade_result")) {
    if (num(e.round) === round && str(e.player) === logId && e.accepted === true) theta = strs(e.theta);
  }
  return theta;
}

/** Number of rounds in the game's schedule (from the game_created event). */
export function totalRounds(log: GameLog): number | null {
  const created = ofType(log, "game_created")[0];
  return created && Array.isArray(created.schedule) ? created.schedule.length : null;
}

/** One player's settlement in a round, as logged by the server (scores event). Exact amounts are
 * fraction strings; ce_* and score are the decimal text of floats. */
export interface Settlement {
  theta: Frac[];
  cost: Frac;
  payoff: Frac;
  bonus: Frac;
  penalty: Frac;
  ce_final: string;
  ce_baseline: string;
  score: string;
  expected_ce_gain_beliefs: string;
  expected_ce_gain_true: string;
}

export interface RoundOutcome {
  round: number;
  state: number;
  stateName: string;
  settlement: Settlement | null;
}

function asSettlement(x: unknown): Settlement | null {
  if (typeof x !== "object" || x === null) return null;
  const r = x as Record<string, unknown>;
  const theta = strs(r.theta);
  const keys = ["cost", "payoff", "bonus", "penalty", "ce_final", "ce_baseline", "score",
    "expected_ce_gain_beliefs", "expected_ce_gain_true"] as const;
  if (!theta || keys.some((k) => typeof r[k] !== "string")) return null;
  return {
    theta,
    cost: r.cost as string,
    payoff: r.payoff as string,
    bonus: r.bonus as string,
    penalty: r.penalty as string,
    ce_final: r.ce_final as string,
    ce_baseline: r.ce_baseline as string,
    score: r.score as string,
    expected_ce_gain_beliefs: r.expected_ce_gain_beliefs as string,
    expected_ce_gain_true: r.expected_ce_gain_true as string,
  };
}

/** Every player's settlement in a round, keyed by log id (seating order). */
export function settlements(log: GameLog, round: number): { logId: string; settlement: Settlement }[] {
  const scores = ofType(log, "scores").find((e) => num(e.round) === round);
  if (!scores || !Array.isArray(scores.players)) return [];
  const out: { logId: string; settlement: Settlement }[] = [];
  for (const p of scores.players as unknown[]) {
    const id = typeof p === "object" && p !== null ? str((p as Record<string, unknown>).player) : null;
    const s = asSettlement(p);
    if (id && s) out.push({ logId: id, settlement: s });
  }
  return out;
}

/** The drawn state of a round and this player's settlement (null until the round is settled). */
export function roundOutcome(log: GameLog, logId: string, round: number): RoundOutcome | null {
  const revealed = ofType(log, "state_revealed").find((e) => num(e.round) === round);
  const state = revealed ? num(revealed.state) : null;
  if (!revealed || state === null) return null;
  return {
    round,
    state,
    stateName: str(revealed.state_name) ?? `state ${state + 1}`,
    settlement: settlements(log, round).find((s) => s.logId === logId)?.settlement ?? null,
  };
}

/** Three-decimal display of a float given as decimal text (certainty equivalents and scores). */
export function fmtDecimal(text: string): string {
  const x = Number(text);
  if (!Number.isFinite(x)) return "?";
  const s = Math.abs(x) < 0.0005 ? "0.000" : Math.abs(x).toFixed(3);
  return x < 0 && s !== "0.000" ? `−${s}` : s;
}

export function decimalClass(text: string): "pos" | "neg" | "zero" {
  const x = Number(text);
  if (!Number.isFinite(x) || Math.abs(x) < 0.0005) return "zero";
  return x > 0 ? "pos" : "neg";
}

export interface GameSummary {
  standings: { logId: string; name: string; total: number }[];
  roundsPlayed: number;
  markets: string[];
  bonuses: { logId: string; name: string; won: number }[];
  rounds: { index: number; market: string; stateName: string; settlements: { logId: string; settlement: Settlement }[] }[];
}

/** Everything the debrief needs, read from the log. Totals come from the game_over event when it
 * exists, otherwise from summing the logged round scores. */
export function gameSummary(log: GameLog): GameSummary {
  const starts = ofType(log, "round_started");
  const rounds = starts
    .map((e) => {
      const index = num(e.round);
      if (index === null) return null;
      const revealed = ofType(log, "state_revealed").find((r) => num(r.round) === index);
      return {
        index,
        market: str(e.market) ?? "?",
        stateName: revealed ? str(revealed.state_name) ?? "?" : "?",
        settlements: settlements(log, index),
      };
    })
    .filter((r): r is NonNullable<typeof r> => r !== null && r.settlements.length > 0);

  const over = ofType(log, "game_over")[0];
  const logged = over && typeof over.standings === "object" && over.standings !== null
    ? (over.standings as Record<string, unknown>)
    : null;
  const standings = log.players.map((p) => {
    const fromEvent = logged ? str(logged[p.log_id]) : null;
    const total = fromEvent !== null
      ? Number(fromEvent)
      : rounds.reduce((acc, r) => acc + Number(r.settlements.find((s) => s.logId === p.log_id)?.settlement.score ?? 0), 0);
    return { logId: p.log_id, name: p.name, total };
  });

  const claims = ofType(log, "claim_result");
  const bonuses = log.players.map((p) => ({
    logId: p.log_id,
    name: p.name,
    won: claims.filter((c) => c.winner === true && str(c.player) === p.log_id).length,
  }));

  const markets: string[] = [];
  for (const r of rounds) if (!markets.includes(r.market)) markets.push(r.market);

  return { standings, roundsPlayed: rounds.length, markets, bonuses, rounds };
}
