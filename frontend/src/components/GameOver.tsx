import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { decimalClass, fmtDecimal, gameSummary } from "../services/log";
import type { GameLog } from "../types/market";
import { fmt, sign, signClass } from "./LivePreview";

const MARKET_LABEL: Record<string, string> = {
  arrow: "Arrow securities",
  real: "complete market",
  incomplete: "incomplete market",
};

const POS = "#3ddc84";
const NEG = "#ff5c6c";

/** Final standings and a certainty-equivalent debrief, all read from the game log. */
export function GameOver({ log, logId }: { log: GameLog; logId: string | null }) {
  const summary = gameSummary(log);
  const data = summary.standings.map((s) => ({ name: s.name, total: Number(s.total.toFixed(3)) }));
  const mine = summary.rounds.map((r) => ({ ...r, own: r.settlements.find((s) => s.logId === logId)?.settlement }));
  const sum = (pick: (s: NonNullable<(typeof mine)[number]["own"]>) => number) =>
    mine.reduce((acc, r) => acc + (r.own ? pick(r.own) : 0), 0);
  const realised = sum((s) => Number(s.score));
  const expected = sum((s) => Number(s.expected_ce_gain_beliefs));

  return (
    <section className="stack" aria-label="Game over">
      <div className="banner good">
        <h2>Game over</h2>
        <p className="muted">
          {summary.roundsPlayed} rounds played · markets: {summary.markets.map((m) => MARKET_LABEL[m] ?? m).join(", ")}
        </p>
      </div>

      <div className="grid">
        <div className="panel">
          <h3>Final scores</h3>
          <div className="chart">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data} margin={{ top: 8, right: 8, bottom: 8, left: 0 }}>
                <CartesianGrid stroke="#1a1a2e" vertical={false} />
                <XAxis dataKey="name" stroke="#8a8aa0" tickLine={false} />
                <YAxis stroke="#8a8aa0" tickLine={false} width={56} />
                <ReferenceLine y={0} stroke="#2a2a44" />
                <Tooltip
                  cursor={{ fill: "rgba(122, 162, 255, 0.08)" }}
                  contentStyle={{ background: "#161624", border: "1px solid #2a2a44", color: "#e0e0e0" }}
                  formatter={(value: number) => [value.toFixed(3), "Total score"]}
                />
                <Bar dataKey="total" radius={[4, 4, 0, 0]}>
                  {data.map((d) => (
                    <Cell key={d.name} fill={d.total < 0 ? NEG : POS} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <table aria-label="Standings">
            <thead>
              <tr>
                <th scope="col">Player</th>
                <th scope="col">Arbitrage bonuses won</th>
                <th scope="col">Total score</th>
              </tr>
            </thead>
            <tbody>
              {summary.standings.map((s) => (
                <tr key={s.logId} className={s.logId === logId ? "highlight" : undefined}>
                  <th scope="row">{s.name}</th>
                  <td>{summary.bonuses.find((b) => b.logId === s.logId)?.won ?? 0}</td>
                  <td className={decimalClass(String(s.total))}>{fmtDecimal(String(s.total))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="panel">
          <h3>Your debrief</h3>
          <dl>
            <dt>Total score (realised)</dt>
            <dd className={decimalClass(String(realised))}>{fmtDecimal(String(realised))}</dd>
            <dt>Expected gain under your beliefs</dt>
            <dd className={decimalClass(String(expected))}>{fmtDecimal(String(expected))}</dd>
          </dl>
          <p className="note">
            Scores are certainty-equivalent gains over doing nothing, in units of today's consumption, plus bonuses
            minus penalties. The expected gain is what your trades were worth before each state was drawn; the gap to
            your realised score is luck.
          </p>
        </div>
      </div>

      <div className="table-wrap">
        <table aria-label="Your rounds">
          <thead>
            <tr>
              <th scope="col">Round</th>
              <th scope="col">Market</th>
              <th scope="col">Drawn state</th>
              <th scope="col">Gain from trading</th>
              <th scope="col">Bonus</th>
              <th scope="col">Penalty</th>
              <th scope="col">Round score</th>
            </tr>
          </thead>
          <tbody>
            {mine.map((r) => {
              const gain = r.own ? String(Number(r.own.ce_final) - Number(r.own.ce_baseline)) : "0";
              return (
                <tr key={r.index}>
                  <th scope="row">{r.index}</th>
                  <td>{MARKET_LABEL[r.market] ?? r.market}</td>
                  <td>{r.stateName}</td>
                  <td className={decimalClass(gain)}>{fmtDecimal(gain)}</td>
                  <td className={r.own ? signClass(r.own.bonus) : "zero"}>{r.own ? fmt(r.own.bonus) : "0.000"}</td>
                  <td className={r.own && sign(r.own.penalty) > 0 ? "neg" : "zero"}>
                    {r.own && sign(r.own.penalty) > 0 ? `−${fmt(r.own.penalty)}` : "0.000"}
                  </td>
                  <td className={r.own ? decimalClass(r.own.score) : "zero"}>{r.own ? fmtDecimal(r.own.score) : "?"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
