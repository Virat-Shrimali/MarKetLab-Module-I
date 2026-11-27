import type { RoundView } from "../types/market";
import { fmt } from "./LivePreview";

/** Quotes beside the payoff table. Nothing is highlighted: spotting a mispricing is the game. */
export function QuoteBoard({ round }: { round: RoundView }) {
  return (
    <table aria-label="Quotes and payoffs">
      <thead>
        <tr>
          <th scope="col">State</th>
          {round.assets.map((a) => <th key={a} scope="col">{a}</th>)}
        </tr>
      </thead>
      <tbody>
        {round.states.map((s, w) => (
          <tr key={s}>
            <th scope="row">{s}</th>
            {round.D[w]?.map((x, n) => <td key={n}>{fmt(x)}</td>)}
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <th scope="row">Price</th>
          {round.quotes.mid.map((q, n) => <td key={n}>{fmt(q)}</td>)}
        </tr>
        {round.quotes.bid && round.quotes.ask && (
          <tr>
            <th scope="row">Bid / ask</th>
            {round.quotes.bid.map((b, n) => <td key={n}>{fmt(b)} / {fmt(round.quotes.ask?.[n] ?? b)}</td>)}
          </tr>
        )}
      </tfoot>
    </table>
  );
}
