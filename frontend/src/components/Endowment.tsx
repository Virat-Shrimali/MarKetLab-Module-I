import type { Frac, RoundView } from "../types/market";
import { consumption, fmt, signClass } from "./LivePreview";

/** The player's endowment and the consumption implied by their current position.
 * `theta` is the last accepted trade this round (null: no trade yet, so consumption = endowment).
 * Advisory display computed exactly; the server validates every trade. */
export function Endowment({ round, theta }: { round: RoundView; theta: Frac[] | null }) {
  const position = theta ?? round.assets.map(() => "0");
  const c = consumption(round, position);
  if (!c) return null;
  return (
    <section className="panel" aria-label="Your consumption">
      <h3>Your consumption</h3>
      <p>
        Today <span className={`big num ${signClass(c.c0)}`}>{fmt(c.c0)}</span>
        {theta && <span className="muted"> (after paying {fmt(c.cost)} for your position)</span>}
      </p>
      <div className="table-wrap">
        <table aria-label="Consumption by state">
          <thead>
            <tr>
              <th scope="col">State</th>
              <th scope="col">Endowment</th>
              <th scope="col">Position pays</th>
              <th scope="col">Consumption</th>
            </tr>
          </thead>
          <tbody>
            {round.states.map((s, w) => {
              const payoff = c.payoff[w];
              const cw = c.states[w];
              return (
                <tr key={s}>
                  <th scope="row">{s}</th>
                  <td>{fmt(round.endowment.states[w] ?? "0")}</td>
                  <td className={payoff ? signClass(payoff) : "zero"}>{payoff ? fmt(payoff) : "0.000"}</td>
                  <td className={cw ? signClass(cw) : "zero"}>{cw ? fmt(cw) : "?"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="note">
        {theta ? `Position: ${round.assets.map((a, n) => `${a} ${fmt(theta[n] ?? "0")}`).join(", ")}.` : "No trade yet this round."}{" "}
        Each accepted trade replaces the previous one.
      </p>
    </section>
  );
}
