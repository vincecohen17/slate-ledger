// The projected-profit card's views (Dec 24). No imports (Node-tested: tests/node/pjview_test.mjs).
// A "unit" is one line on the card: a single open bet, or every bet on the same number folded into one (an arb, a
// middle, a hedge: projected.js summary() links them). Each unit has a worst and a best result and the gap between
// them, its swing; units are then grouped by the day they settle, by game, or listed by swing. picksOf turns the same
// rows into one line per leg ("By pick"), trackOf into one game's picks by player (the game page's My bets tab).

export const RARE = 0.05;        // a linked group's result under this chance (a middle landing) is "also", not the swing

const lo = (xs) => xs.reduce((a, x) => (x < a ? x : a), Infinity), hi = (xs) => xs.reduce((a, x) => (x > a ? x : a), -Infinity);
const firstOf = (xs) => xs.filter(Boolean).reduce((a, t) => (!a || t < a ? t : a), "");
const lastOf = (xs) => xs.filter(Boolean).reduce((a, t) => (t > a ? t : a), "");
const risk = (r) => Math.max(0, -(r.lose || 0));

// every bet on the same number as one unit: its results by region, a rare one (a middle landing) kept apart as "also"
function groupOf(link, meta = () => ({})) {
  const rs = link.rows, ms = rs.map((x) => meta(x.b) || {});
  const reg = (link.regions || []).filter((g) => g.p > 0.0005);
  const main = reg.filter((g) => g.p >= RARE), use = main.length ? main : reg;
  const worst = use.length ? lo(use.map((g) => g.pay)) : 0, best = use.length ? hi(use.map((g) => g.pay)) : 0;
  const staked = rs.reduce((s, x) => s + risk(x), 0);
  return { kind: "group", key: `g|${rs.map((x) => x.b.id).join("+")}`, name: link.name, rows: rs, regions: reg, worst, best, swing: best - worst,
    ev: reg.reduce((s, g) => s + g.p * g.pay, 0), p: null, staked, locked: worst >= -0.005 && best - worst <= Math.max(0.05, 0.02 * staked),
    also: main.length ? reg.filter((g) => g.p < RARE && (g.pay > best + 0.005 || g.pay < worst - 0.005)) : [],
    day: lastOf(ms.map((m) => m.day)), start: firstOf(ms.map((m) => m.start)), games: [...new Set(ms.flatMap((m) => m.games || []))] };
}

// rows: projected.js project() rows, after summary() set r.link on linked ones. meta(b) -> {day, start, games}.
export function unitsOf(rows, meta = () => ({})) {
  const out = [], seen = new Set();
  for (const r of rows) {
    if (r.link) {
      if (seen.has(r.link)) continue;
      seen.add(r.link);
      out.push(groupOf(r.link, meta));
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

// "By pick" (Dec 25): every open leg once, across all the bets it sits in (a single, or one leg of a parlay). For each
// bet, q = the chance its other open legs hit. If this pick hits the bet is worth q * win + (1 - q) * lose; if it
// misses the bet is lost. best / worst are those two sums over its bets and swing the gap: what rides on the pick.
// ev = those bets' expected result now, top = what they pay if everything in them hits. A parlay counts under each of
// its legs, so picks do not add up to the card's total. rows: project() rows; startOf(gameId) -> ISO start.
const nrm = (x) => String(x ?? "").toLowerCase().replace(/[^a-z0-9]+/g, "");
const pushedLeg = (x) => x.src === "final" && x.p === 0.5;
export const pickKey = (leg) => `${leg.gameId || ""}|${String(leg.market || "").replace(/_?alternate_?/, "")}|${nrm(leg.player || leg.team)}|${nrm(leg.side)}|${leg.point ?? ""}`;
export function picksOf(rows, startOf = () => "") {
  const m = new Map();
  for (const r of rows) {
    if (r.push || r.p == null) continue;
    const legs = (r.srcs || []).filter((x) => x.leg && x.p != null);
    if (!legs.length || legs.some((x) => x.p <= 0.0005)) continue;              // no legs known, or already lost
    legs.forEach((x, i) => {
      if (x.p >= 0.9995 || pushedLeg(x)) return;                                 // decided: nothing rides on it now
      const q = legs.reduce((a, y, j) => (j === i || pushedLeg(y) ? a : a * y.p), 1);
      const hit = q * r.win + (1 - q) * r.lose, key = pickKey(x.leg);
      if (!m.has(key)) m.set(key, { kind: "pick", key: `p|${key}`, name: x.leg.label || "", leg: x.leg, src: x, gameId: x.leg.gameId || "", start: startOf(x.leg.gameId) || "",
        p: x.p, n: 0, bets: [], best: 0, worst: 0, ev: 0, staked: 0, top: 0 });
      const k = m.get(key);
      k.n++; k.bets.push({ row: r, q, hit, miss: r.lose, swing: hit - r.lose });
      k.best += hit; k.worst += r.lose; k.ev += r.ev || 0; k.staked += risk(r); k.top += r.win;
    });
  }
  const out = [...m.values()];
  for (const k of out) { k.swing = k.best - k.worst; k.bets.sort((a, b) => b.swing - a.swing); }
  return out.sort((a, b) => b.swing - a.swing || b.n - a.n || a.name.localeCompare(b.name));
}

// "This game" (Dec 25): every pick of the open bets that sits in one game, for following it while it is on. Unlike
// picksOf it keeps decided picks (won / lost / push) and says what each bet still needs. A bet already lost on another
// leg has nothing riding on the pick: it is counted apart (deadN), and a pick with only such bets is "off". For an
// open pick best / worst / swing are as in picksOf; a decided pick's bets are worth what they are worth now (swing 0).
// Bets on the same number (r.link, set by projected.js summary(): call it on the rows first) are one "group" line.
// Picks are grouped by player, the game's own lines (moneyline, spread, totals) first, then the most riding.
const RANK = { open: 0, won: 1, push: 2, off: 3, lost: 4 };
const stateOf = (x) => (x.p <= 0.0005 ? "lost" : pushedLeg(x) ? "push" : x.p >= 0.9995 ? "won" : "open");
export function trackOf(rows, gameId) {
  const m = new Map(), mine = [], linked = [], seen = new Set();
  rows.forEach((r) => {
    if (r.push || r.p == null) return;
    const legs = (r.srcs || []).filter((x) => x.leg && x.p != null);
    if (!legs.some((x) => (x.leg.gameId || "") === gameId)) return;
    mine.push(r);
    if (r.link) {                                    // an arb, a middle, a hedge: one line, as on the card
      if (!seen.has(r.link)) { seen.add(r.link); const x = legs.find((y) => (y.leg.gameId || "") === gameId), u = groupOf(r.link);
        linked.push({ ...u, key: `t|${u.key}`, leg: x.leg, src: x, gameId, state: "open", n: u.rows.length }); }
      return;
    }
    legs.forEach((x, i) => {
      if ((x.leg.gameId || "") !== gameId) return;
      const key = pickKey(x.leg), st = stateOf(x);
      if (!m.has(key)) m.set(key, { kind: "pick", key: `t|${key}`, name: x.leg.label || "", leg: x.leg, src: x, gameId, p: x.p, state: st,
        n: 0, bets: [], dead: [], deadN: 0, best: 0, worst: 0, ev: 0, staked: 0, top: 0 });
      const k = m.get(key);
      const others = legs.filter((y, j) => j !== i).map((y) => ({ name: y.leg.label || "", p: y.p, state: stateOf(y), here: (y.leg.gameId || "") === gameId, gameId: y.leg.gameId || "" }));
      if (others.some((y) => y.state === "lost")) { k.deadN++; k.dead.push({ row: r, others }); return; }
      const q = legs.reduce((a, y, j) => (j === i || pushedLeg(y) ? a : a * y.p), 1);
      const hit = st === "open" ? q * r.win + (1 - q) * r.lose : st === "lost" ? r.lose : r.ev || 0, miss = st === "open" ? r.lose : hit;
      k.n++; k.bets.push({ row: r, q, hit, miss, swing: hit - miss, others });
      k.best += hit; k.worst += miss; k.ev += st === "lost" ? r.lose : r.ev || 0; k.staked += risk(r); k.top += r.win;
    });
  });
  const picks = [...m.values(), ...linked], count = { open: 0, won: 0, lost: 0, push: 0, off: 0 }, g = new Map();
  for (const k of picks) {
    if (k.kind === "pick") { k.swing = k.best - k.worst; k.bets.sort((a, b) => b.swing - a.swing); }
    if (!k.n && k.state === "open") k.state = "off";
    count[k.state]++;
    const gk = k.leg.player ? nrm(k.leg.player) : "";
    if (!g.has(gk)) g.set(gk, { key: gk, name: k.leg.player || "Game result", leg: k.leg, picks: [], swing: 0 });
    const s = g.get(gk); s.picks.push(k); s.swing += k.swing;
  }
  const groups = [...g.values()].sort((a, b) => (a.key === "") - (b.key === "") ? (a.key === "" ? -1 : 1) : b.swing - a.swing || a.name.localeCompare(b.name));
  for (const s of groups) s.picks.sort((a, b) => RANK[a.state] - RANK[b.state] || b.swing - a.swing || a.name.localeCompare(b.name));
  const multi = (r) => new Set((r.srcs || []).filter((x) => x.leg).map((x) => x.leg.gameId || "")).size > 1;
  return { groups, count, rows: mine, nBets: mine.length, across: mine.filter(multi).length, swing: picks.reduce((a, k) => Math.max(a, k.swing), 0) };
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
