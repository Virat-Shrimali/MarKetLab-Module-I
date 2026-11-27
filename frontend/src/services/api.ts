import type {
  AdvanceResult,
  ApiError,
  ClaimResult,
  CreatedGame,
  CreateGameRequest,
  GameLog,
  RoundView,
  TradeResult,
} from "../types/market";

/** Thrown for any non-2xx response; `message` is the server's plain-language sentence. */
export class ApiFailure extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  } catch {
    throw new ApiFailure(0, "Cannot reach the server. Check your connection and try again.");
  }
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as ApiError | null;
    throw new ApiFailure(res.status, body?.detail ?? `Request failed (${res.status}).`);
  }
  return (await res.json()) as T;
}

const post = (playerId: string, theta: string[]) =>
  ({ method: "POST", body: JSON.stringify({ player_id: playerId, theta }) }) satisfies RequestInit;

export const api = {
  round: (gameId: string, playerId: string) =>
    call<RoundView>(`/games/${gameId}/round?player_id=${encodeURIComponent(playerId)}`),
  trade: (gameId: string, playerId: string, theta: string[]) =>
    call<TradeResult>(`/games/${gameId}/trade`, post(playerId, theta)),
  claim: (gameId: string, playerId: string, theta: string[]) =>
    call<ClaimResult>(`/games/${gameId}/arbitrage-claim`, post(playerId, theta)),
  createGame: (body: CreateGameRequest) =>
    call<CreatedGame>("/games", { method: "POST", body: JSON.stringify(body) }),
  advance: (gameId: string) => call<AdvanceResult>(`/games/${gameId}/host/advance`, { method: "POST" }),
  log: (gameId: string) => call<GameLog>(`/games/${gameId}/log`),
  liveUrl: (gameId: string, playerId: string) =>
    `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/games/${gameId}/live?player_id=${encodeURIComponent(playerId)}`,
};
