import type { RoundView } from "../types/market";

const LABEL = { arrow: "Arrow securities", real: "complete market", incomplete: "incomplete market" } as const;

export function RoundStatus({ round, rank }: { round: RoundView; rank?: number }) {
  return (
    <header>
      <h2>Round {round.index} · {LABEL[round.market]} · {round.assets.length} assets</h2>
      {rank !== undefined && <span>Complete (rank {rank} of {round.states.length})</span>}
    </header>
  );
}
