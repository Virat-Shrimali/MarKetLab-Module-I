import type { Frac, RoundView } from "../types/market";

/** Exact rational arithmetic on BigInt so the advisory preview can never disagree with the server on a sign. */
interface Q { n: bigint; d: bigint }

const gcd = (a: bigint, b: bigint): bigint => (b === 0n ? (a < 0n ? -a : a) : gcd(b, a % b));
const norm = (n: bigint, d: bigint): Q => {
  const g = gcd(n, d) || 1n;
  return d < 0n ? { n: -n / g, d: -d / g } : { n: n / g, d: d / g };
};

/** Parse "a/b" or a decimal such as "-0.5"; returns null for anything else. */
export function parse(x: string): Q | null {
  const s = x.trim();
  const frac = /^([+-]?\d+)\/(\d+)$/.exec(s);
  if (frac) return frac[2] === "0" ? null : norm(BigInt(frac[1]!), BigInt(frac[2]!));
  const dec = /^([+-]?)(\d*)(?:\.(\d+))?$/.exec(s);
  if (!dec || (dec[2] === "" && !dec[3])) return null;
  const digits = dec[3] ?? "";
  const n = BigInt((dec[2] || "0") + digits) * (dec[1] === "-" ? -1n : 1n);
  return norm(n, 10n ** BigInt(digits.length));
}

const add = (a: Q, b: Q) => norm(a.n * b.d + b.n * a.d, a.d * b.d);
const mul = (a: Q, b: Q) => norm(a.n * b.n, a.d * b.d);
const zero: Q = { n: 0n, d: 1n };

/** Three-decimal display of an exact fraction string, with an explicit minus sign (never colour alone). */
export function fmt(x: Frac | Q): string {
  const q = typeof x === "string" ? parse(x) : x;
  if (!q) return "?";
  const scaled = (q.n * 1000n * 2n + (q.n < 0n ? -q.d : q.d)) / (2n * q.d); // round half away from zero
  const sign = scaled < 0n ? "−" : "";
  const abs = scaled < 0n ? -scaled : scaled;
  return `${sign}${abs / 1000n}.${(abs % 1000n).toString().padStart(3, "0")}`;
}

export function preview(round: RoundView, input: string[]) {
  const theta = input.map((s) => (s.trim() === "" ? zero : parse(s)));
  if (theta.some((t) => t === null) || theta.length !== round.assets.length) return null;
  const t = theta as Q[];
  const price = round.quotes.mid.map((p) => parse(p) ?? zero);
  const cost = t.reduce((acc, ti, n) => add(acc, mul(ti, price[n] ?? zero)), zero);
  const payoff = round.D.map((row) => row.reduce((acc, x, n) => add(acc, mul(parse(x) ?? zero, t[n] ?? zero)), zero));
  return { cost, payoff };
}

/** Advisory only: the server result is the one that counts. */
export function LivePreview({ round, input }: { round: RoundView; input: string[] }) {
  const p = preview(round, input);
  if (!p) return <p role="alert">Enter one number per asset, such as 2 or −0.5.</p>;
  return (
    <dl aria-label="Live preview (advisory)">
      <dt>Cost today</dt>
      <dd>{fmt(p.cost)}</dd>
      {round.states.map((s, w) => (
        <div key={s}>
          <dt>Payoff in {s}</dt>
          <dd>{fmt(p.payoff[w] ?? zero)}</dd>
        </div>
      ))}
    </dl>
  );
}

/* ---------------------------------------------------------------- frontend v1 helpers */
export type { Q };

/** Sign of an exact number: -1, 0 or 1. */
export function sign(x: Frac | Q): -1 | 0 | 1 {
  const q = typeof x === "string" ? parse(x) : x;
  if (!q || q.n === 0n) return 0;
  return q.n < 0n ? -1 : 1;
}

/** CSS class for a signed number: green positive, red negative, white zero. */
export function signClass(x: Frac | Q): "pos" | "neg" | "zero" {
  const s = sign(x);
  return s > 0 ? "pos" : s < 0 ? "neg" : "zero";
}

/** Consumption after holding portfolio theta (advisory, exact): today c0 = e0 - s.theta,
 * in state w c_w = e_w + (D theta)_w. Returns null if theta or the round data cannot be parsed. */
export function consumption(round: RoundView, theta: Frac[]) {
  const p = preview(round, theta);
  const e0 = parse(round.endowment.c0);
  const e = round.endowment.states.map((x) => parse(x));
  if (!p || !e0 || e.some((x) => x === null)) return null;
  const negCost = norm(-p.cost.n, p.cost.d);
  return {
    cost: p.cost,
    payoff: p.payoff,
    c0: add(e0, negCost),
    states: (e as Q[]).map((ew, w) => add(ew, p.payoff[w] ?? zero)),
  };
}
