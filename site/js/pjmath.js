// The arithmetic behind one open bet on the projected-profit card, as plain rows. No imports (Node-tested:
// tests/node/pjmath_test.mjs). projected.js renders the rows under each bet ("show the math").
const pc = (x) => `${(x * 100).toFixed(1)}%`;

// where a leg's chance comes from, in plain words (projected.js legRaw's src)
const SRC = {
  live: "the engine's live number for this bet: the score, clock and box score now",
  "live market": "the sharp books' number, with his live stat",
  "live model": "our live model from the score and clock",
  now: "the sharp books right now, vig removed",
  "last pre-game": "the last sharp number before the start",
  final: "the final result",
  "when logged": "no current number on the board: the fair when it was logged",
  "no price": "no book prices this bet and no fair was logged: shown at the chance its own price implies",
  "his last games": "his last games (no book prices this stat)",
};
export function srcWords(x) {
  if (!x) return "";
  return `${SRC[x.src] || x.src || ""}${x.est && x.src !== "his last games" ? " (an estimate: no book prices this exact line)" : x.est ? " (an estimate)" : ""}${x.held ? " · last live reading" : ""}`;
}

// p: the bet's chance now; was: its fair when logged; win / lose: what it pays either way (lose is negative, 0 for a
// free bet); legs: [{label, p, src, est, held}]; fmt: money or units; fp: how a chance is written (default a percent).
export function betMath({ p, was = null, win, lose, legs = [] }, fmt = (x) => x.toFixed(2), fp = pc) {
  const be = lose < 0 && win - lose > 0 ? -lose / (win - lose) : 0;
  const ev = p * win + (1 - p) * lose, value = lose < 0 ? ev / -lose : null;
  const pts = (x) => `${x >= 0 ? "+" : ""}${(x * 100).toFixed(1)} pts ${x >= 0 ? "over" : "under"} break-even`;
  const rows = [{ k: "Break-even", v: pc(be), n: lose < 0 ? `risk ${fmt(-lose)} to win ${fmt(win)}: ${fmt(-lose)} ÷ (${fmt(-lose)} + ${fmt(win)})` : "nothing of yours is at risk" }];
  if (was != null) rows.push({ k: "Fair when logged", v: fp(was), n: pts(was - be) });
  const live = legs.filter((l) => !(l.src === "final" && l.p === 0.5));
  if (legs.length > 1) {
    for (const l of legs) rows.push({ k: l.label || "Leg", leg: true, v: l.src === "final" && l.p === 0.5 ? "push" : fp(l.p), n: l.src === "final" && l.p === 0.5 ? "drops out of the parlay" : srcWords(l) });
    rows.push({ k: "All legs", v: fp(p), n: live.map((l) => pc(l.p)).join(" × ") });
  } else rows.push({ k: "Fair now", v: fp(p), n: `${srcWords(legs[0])}${legs[0] ? " · " : ""}${pts(p - be)}` });
  rows.push({ k: "Expected", v: fmt(ev), n: `${pc(p)} × ${fmt(win)} + ${pc(1 - p)} × ${fmt(lose)}` });
  if (value != null) rows.push({ k: "Value now", v: `${value >= 0 ? "+" : ""}${(value * 100).toFixed(1)}%`, n: `expected ${fmt(ev)} ÷ ${fmt(-lose)} at risk` });
  return { be, ev, value, rows };
}

// when a bet starts: its earliest leg's start (a leg with no start of its own takes its game's via startOf(gameId)),
// else the bet's own start; "" when nothing is known. ISO strings, so they compare as text.
export function firstStart(b, startOf = () => null) {
  const ts = (b.legs || []).map((l) => l.commence || startOf(l.gameId)).filter(Boolean);
  if (!ts.length) return b.commence || startOf(b.gameId) || "";
  return ts.reduce((a, t) => (t < a ? t : a));
}

// when a bet ends: its latest leg's start (the day it settles on); "" when nothing is known
export function lastStart(b, startOf = () => null) {
  const ts = (b.legs || []).map((l) => l.commence || startOf(l.gameId)).filter(Boolean);
  if (!ts.length) return b.commence || startOf(b.gameId) || "";
  return ts.reduce((a, t) => (t > a ? t : a));
}

// sort order for the projected-profit card: earliest first start first, bets with no known start last
export function byFirstStart(startOf = () => null) {
  return (a, b) => {
    const x = firstStart(a, startOf), y = firstStart(b, startOf);
    return x && y ? x.localeCompare(y) : x ? -1 : y ? 1 : 0;
  };
}
