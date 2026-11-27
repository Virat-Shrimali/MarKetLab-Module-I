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
