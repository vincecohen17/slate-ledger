// The projected-profit card's views (Dec 24). No imports (Node-tested: tests/node/pjview_test.mjs).
// A "unit" is one line on the card: a single open bet, or every bet on the same number folded into one (an arb, a
// middle, a hedge: projected.js summary() links them). Each unit has a worst and a best result and the gap between
// them, its swing; units are then grouped by the day they settle, by game, or listed by swing.

export const RARE = 0.05;        // a linked group's result under this chance (a middle landing) is "also", not the swing

const lo = (xs) => xs.reduce((a, x) => (x < a ? x : a), Infinity), hi = (xs) => xs.reduce((a, x) => (x > a ? x : a), -Infinity);
const firstOf = (xs) => xs.filter(Boolean).reduce((a, t) => (!a || t < a ? t : a), "");
const lastOf = (xs) => xs.filter(Boolean).reduce((a, t) => (t > a ? t : a), "");
const risk = (r) => Math.max(0, -(r.lose || 0));

// rows: projected.js project() rows, after summary() set r.link on linked ones. meta(b) -> {day, start, games}.
export function unitsOf(rows, meta = () => ({})) {
  const out = [], seen = new Set();
  for (const r of rows) {
    if (r.link) {
      if (seen.has(r.link)) continue;
      seen.add(r.link);
      const rs = r.link.rows, ms = rs.map((x) => meta(x.b) || {});
      const reg = (r.link.regions || []).filter((g) => g.p > 0.0005);
      const main = reg.filter((g) => g.p >= RARE), use = main.length ? main : reg;
      const worst = use.length ? lo(use.map((g) => g.pay)) : 0, best = use.length ? hi(use.map((g) => g.pay)) : 0;
      const staked = rs.reduce((s, x) => s + risk(x), 0);
      out.push({ kind: "group", key: `g|${rs.map((x) => x.b.id).join("+")}`, name: r.link.name, rows: rs, regions: reg, worst, best, swing: best - worst,
        ev: reg.reduce((s, g) => s + g.p * g.pay, 0), p: null, staked, locked: worst >= -0.005 && best - worst <= Math.max(0.05, 0.02 * staked),
        also: main.length ? reg.filter((g) => g.p < RARE && (g.pay > best + 0.005 || g.pay < worst - 0.005)) : [],
        day: lastOf(ms.map((m) => m.day)), start: firstOf(ms.map((m) => m.start)), games: [...new Set(ms.flatMap((m) => m.games || []))] });
    } else {
      const m = meta(r.b) || {}, open = !r.push && r.p != null;
      const worst = open ? r.lose || 0 : 0, best = open ? r.win || 0 : 0;
      out.push({ kind: "bet", key: `b|${r.b.id}`, name: r.b.label || r.b.selection || "", rows: [r], regions: null, worst, best, swing: best - worst,
        ev: open ? r.ev || 0 : 0, p: open ? r.p : null, staked: open ? risk(r) : 0, locked: false, also: [],
        day: m.day || "", start: m.start || "", games: m.games || [] });
    }
  }
  return out;
}

const byStart = (a, b) => (a.start && b.start ? a.start.localeCompare(b.start) : a.start ? -1 : b.start ? 1 : 0);
const total = (key, us) => ({ key, units: us, n: us.reduce((s, u) => s + u.rows.length, 0), staked: us.reduce((s, u) => s + u.staked, 0),
  ev: us.reduce((s, u) => s + u.ev, 0), worst: us.reduce((s, u) => s + u.worst, 0), best: us.reduce((s, u) => s + u.best, 0), start: firstOf(us.map((u) => u.start)) });

// view "day": a section per settle day, soonest first ("" = not known, last); "game": per game id, bets across games
// under "*"; "swing": one section, biggest swing first. A section's worst / best are the sums of its rows'.
export function sections(units, view = "day") {
  if (view === "swing") return [total("swing", [...units].sort((a, b) => b.swing - a.swing || Math.abs(b.ev) - Math.abs(a.ev)))];
  const keyOf = view === "game" ? (u) => (u.games.length === 1 ? u.games[0] : u.games.length ? "*" : "") : (u) => u.day || "";
  const m = new Map();
  for (const u of units) { const k = keyOf(u); if (!m.has(k)) m.set(k, []); m.get(k).push(u); }
  const secs = [...m].map(([k, us]) => total(k, [...us].sort(byStart)));
  const tail = (k) => (k === "" ? 2 : k === "*" ? 1 : 0);
  return secs.sort((a, b) => tail(a.key) - tail(b.key) || (view === "game" ? byStart(a, b) : a.key.localeCompare(b.key)));
}

// the swing bar: a track whose middle (50%) is zero and whose half-width is M (the card's biggest loss or win)
export const scaleOf = (units) => units.reduce((a, u) => Math.max(a, Math.abs(u.worst), Math.abs(u.best)), 0) || 1;
export function barOf(u, M) {
  const at = (x) => Math.max(0, Math.min(100, 50 + (x / (M || 1)) * 50));
  return { l: at(u.worst), r: at(u.best), e: at(u.ev) };
}

// The spread of the total result, for the Range tile: dist [[amount, chance]] -> n bars from lo (worst) to hi (best).
// An edge sits at zero, so each bar is all loss or all gain. Bars carry l / w (percent of the track, the same scale as
// the range bar under them) and h (height, the tallest = 1).
export function histOf(dist, lo, hi, n = 30) {
  const span = hi - lo;
  if (!(span > 0.005) || !dist.length) return [];
  const kNeg = hi <= 0 ? n : lo >= 0 ? 0 : Math.max(1, Math.min(n - 1, Math.round((n * -lo) / span))), kPos = n - kNeg;
  const cut = Math.max(lo, Math.min(hi, 0)), edges = [];
  for (let i = 0; i < kNeg; i++) edges.push(lo + ((cut - lo) * i) / kNeg);
  for (let i = 0; i <= kPos; i++) edges.push(kPos ? cut + ((hi - cut) * i) / kPos : cut);
  const bins = edges.slice(0, -1).map((x0, i) => ({ x0, x1: edges[i + 1], p: 0, n: 0, lo: null, hi: null }));
  for (const [x, p] of dist) {
    if (!(p > 0)) continue;
    let i = bins.findIndex((b) => x >= b.x0 - 1e-9 && x < b.x1 - 1e-9);
    if (i < 0) i = x < lo ? 0 : bins.length - 1;
    const b = bins[i];
    b.p += p; b.n++;                                   // n: distinct results in the bar; lo / hi: their real span
    b.lo = b.lo == null || x < b.lo ? x : b.lo; b.hi = b.hi == null || x > b.hi ? x : b.hi;
  }
  const top = bins.reduce((a, b) => Math.max(a, b.p), 0) || 1, all = bins.reduce((a, b) => a + b.p, 0) || 1;
  let c = 0;                                           // c: the chance of ending in this bar or a lower one
  return bins.map((b) => { c += b.p; return { ...b, c: Math.min(1, c / all), l: ((b.x0 - lo) / span) * 100, w: ((b.x1 - b.x0) / span) * 100, h: b.p / top }; });
}

// the amount the total stays at or under with chance q (dist need not be sorted)
export function quantOf(dist, q) {
  const xs = [...dist].sort((a, b) => a[0] - b[0]), all = xs.reduce((s, [, p]) => s + p, 0);
  let c = 0;
  for (const [x, p] of xs) { c += p; if (c >= q * all - 1e-12) return x; }
  return xs.length ? xs.at(-1)[0] : 0;
}
