import { decimalClass, fmtDecimal, type RoundOutcome } from "../services/log";
import type { RoundView } from "../types/market";
import { consumption, fmt, signClass } from "./LivePreview";

/** A settled round: the drawn state, what the position paid, consumption and the score breakdown
 * (docs/game-rules.md 6: score = CE(final plan) - CE(no trade) + bonus - penalty, in c0 units). */
export function RoundResult({
  round,
  outcome,
  waitingText,
}: {
  round: RoundView;
  outcome: RoundOutcome | null;
  /** Shown under the result; null hides it (for example when the game is over). */
  waitingText: string | null;
}) {
  if (!outcome) return <p role="status">Settling round {round.index}…</p>;
  const s = outcome.settlement;
  const theta = s?.theta ?? round.assets.map(() => "0");
  const c = consumption(round, theta);
  const ceGain = s ? String(Number(s.ce_final) - Number(s.ce_baseline)) : "0";

  return (
    <section className="stack" aria-label={`Round ${round.index} result`}>
      <div className="banner">
        <h2>
          Round {round.index} settled · drawn state: <span className="pos">{outcome.stateName}</span>
        </h2>
        {s && (
          <p className="big num">
            Round score <span className={decimalClass(s.score)}>{fmtDecimal(s.score)}</span>
          </p>
        )}
      </div>

      <div className="grid">
        <div className="stack">
          {c && (
            <div className="table-wrap">
              <table aria-label="Payoff and consumption by state">
                <thead>
                  <tr>
                    <th scope="col">State</th>
                    <th scope="col">Position pays</th>
                    <th scope="col">Consumption</th>
                  </tr>
                </thead>
                <tbody>
                  {round.states.map((name, w) => {
                    const pay = c.payoff[w];
                    const cw = c.states[w];
                    return (
                      <tr key={name} className={w === outcome.state ? "highlight" : undefined}>
                        <th scope="row">
                          {name}
                          {w === outcome.state ? " (drawn)" : ""}
                        </th>
                        <td className={pay ? signClass(pay) : "zero"}>{pay ? fmt(pay) : "0.000"}</td>
                        <td className={cw ? signClass(cw) : "zero"}>{cw ? fmt(cw) : "?"}</td>
                      </tr>
                    );
                  })}
                </tbody>
                <tfoot>
                  <tr>
                    <th scope="row">Today</th>
                    <td className={signClass(c.cost)}>{c.cost.n === 0n ? "0.000" : `cost ${fmt(c.cost)}`}</td>
                    <td className={signClass(c.c0)}>{fmt(c.c0)}</td>
                  </tr>
                </tfoot>
              </table>
            </div>
          )}
          {round.implied_psi && (
            <div className="panel">
              <h3>Implied state prices</h3>
              <dl>
                {round.states.map((name, w) => {
                  const psi = round.implied_psi?.[w] ?? "0";
                  return (
                    <div key={name}>
                      <dt>{name}</dt>
                      <dd className={signClass(psi) === "pos" ? "zero" : "neg"}>{fmt(psi)}</dd>
                    </div>
                  );
                })}
              </dl>
              {round.implied_psi.some((p) => signClass(p) !== "pos") && (
                <p className="note">
                  A state price of zero or below means some portfolio pays something for nothing: the quotes
                  admitted an arbitrage.
                </p>
              )}
            </div>
          )}
        </div>

        {s && (
          <div className="panel">
            <h3>Score breakdown</h3>
            <dl>
              <dt>Certainty equivalent, your plan</dt>
              <dd>{fmtDecimal(s.ce_final)}</dd>
              <dt>Certainty equivalent, no trade</dt>
              <dd>{fmtDecimal(s.ce_baseline)}</dd>
              <dt>Gain from trading</dt>
              <dd className={decimalClass(ceGain)}>{fmtDecimal(ceGain)}</dd>
              <dt>Arbitrage bonus</dt>
              <dd className={signClass(s.bonus)}>{fmt(s.bonus)}</dd>
              <dt>Penalties</dt>
              <dd className={signClass(s.penalty) === "pos" ? "neg" : "zero"}>
                {signClass(s.penalty) === "pos" ? `−${fmt(s.penalty)}` : fmt(s.penalty)}
              </dd>
              <dt>Round score</dt>
              <dd className={decimalClass(s.score)}>{fmtDecimal(s.score)}</dd>
            </dl>
            <p className="note">
              Expected gain before the draw: {fmtDecimal(s.expected_ce_gain_beliefs)} under your beliefs,{" "}
              {fmtDecimal(s.expected_ce_gain_true)} under the true probabilities. The difference between that and
              your round score is luck.
            </p>
          </div>
        )}
      </div>

      {waitingText && (
        <p className="waiting" role="status">
          {waitingText}
        </p>
      )}
    </section>
  );
}
