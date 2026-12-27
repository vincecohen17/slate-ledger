// Live takes (Dec 27, Vince: "a window that'll show bets like this so I can find them and bet them using the link" ... "consistently
// updating bet size at that price and if possible next prices like full book so it can tell me how much to bet for a certain EV
// threshold"). Every exchange price that beats the sharp fair, thin and off-by-rule ones included, with the book behind it.
// No imports, so Node can test it: node tests/node/takelive_test.mjs.
// cost = what a winning $1 contract costs all-in; EV = fair / cost - 1, the return per $1 staked; a level = [cost, dollars that can be
// staked at it]. e.lv is the book as the last fast pass read it (best price first); without it the one price and its size stand in.
export const EXCH = { novig: "Novig", prophetx: "ProphetX", kalshi: "Kalshi", polymarket_us: "Polymarket US" };
export const costOf = (e) => e.cost ?? (e.am > 0 ? 100 / (e.am + 100) : -e.am / (-e.am + 100));

export function levelsOf(e) {
  if (Array.isArray(e.lv) && e.lv.length)
    return e.lv.filter((l) => Array.isArray(l) && l[0] > 0 && l[0] < 1 && l[1] > 0).map((l) => [l[0], l[1]]).sort((a, b) => a[0] - b[0]);
  return e.avail != null && e.avail > 0 ? [[costOf(e), e.avail]] : [];
}

// How much can go on with every dollar at minEv or better: the levels whose own price clears it, best first.
// -> { stake, cost (blended over them), ev (at that blend), exp (dollars expected), levels (how many), worst (the last price taken) }
export function stakeFor(levels, fair, minEv = 0) {
  let stake = 0, contracts = 0, n = 0, worst = null;
  for (const [c, d] of levels || []) {
    if (!(c > 0) || fair / c - 1 < minEv - 1e-9 || c > fair) break;
    stake += d; contracts += d / c; n++; worst = c;
  }
  if (!stake) return { stake: 0, cost: null, ev: null, exp: 0, levels: 0, worst: null };
  const cost = stake / contracts, ev = fair / cost - 1;
  return { stake, cost, ev, exp: stake * ev, levels: n, worst };
}

const SORTS = {
  edge: (a, b) => b.edge - a.edge || b.ev - a.ev,
  ev: (a, b) => b.ev - a.ev || b.edge - a.edge,
  exp: (a, b) => b.fill.exp - a.fill.exp || b.edge - a.edge,
  soon: (a, b) => a.startsIn - b.startsIn || b.edge - a.edge,
};
export const MIN_SIZE = 10, WITHIN_H = 3;

// edges = the board's edges with the fast read laid over them; f = { minEv, sort, venue, league, minSize, within }
// minSize = dollars the book must hold with every dollar at minEv or better (default $10; 0 = any size, unread books too);
// within = hours until the game starts (default 3; 0 = any start). Dec 27, Vince: most rows were a cent of Polymarket dust,
// and big edges from the night before are gone by game time. A row whose book was read is priced at what its stake gets
// (cost, edge and ev are the blend over the levels at the bar), not at the top of the book.
// -> { rows, total (every candidate), thin (at the bar and starting soon, but too little money or book unread),
//      later (real, but starts after the window), hidden (under the EV bar, or another venue / league) }
export function liveRows(edges, f = {}, now = Date.now()) {
  const minEv = f.minEv ?? 0.05, minSize = f.minSize ?? MIN_SIZE, within = f.within ?? WITHIN_H, soon = now + 2 * 60000;
  const all = (edges || []).filter((e) => EXCH[e.book] && !e.pickem && !e.model && !e.est && !e.live && (e.fairWeight ?? 0) >= 2 &&
    e.edge >= 0.005 && e.edge < 0.25 && costOf(e) > 0.03 && costOf(e) < 0.97 && new Date(e.commence).getTime() > soon);
  const rows = [];
  let thin = 0, later = 0;
  for (const e of all) {
    const top = costOf(e), levels = levelsOf(e);
    if (e.fair / top - 1 < minEv - 1e-9) continue;
    if (f.venue && f.venue !== "All" && e.book !== f.venue) continue;
    if (f.league && f.league !== "All" && e.league !== f.league) continue;
    const fill = stakeFor(levels, e.fair, minEv), startsIn = new Date(e.commence).getTime() - now;
    const inWin = !(within > 0) || startsIn <= within * 3600e3;
    if (!(levels.length ? fill.stake > 0 && fill.stake >= minSize : minSize <= 0)) { if (inWin) thin++; continue; }
    if (!inWin) { later++; continue; }
    const cost = fill.stake ? fill.cost : top;
    rows.push({ ...e, cost, top, edge: e.fair - cost, ev: e.fair / cost - 1, levels, sized: levels.length > 0, fill, startsIn });
  }
  rows.sort(SORTS[f.sort] || SORTS.edge);
  return { rows, total: all.length, thin, later, hidden: all.length - rows.length - thin - later };
}

// seen = { row key: when the page first saw it (ms) }: a row is new for its first few minutes
export const isNew = (seen, key, now = Date.now(), ms = 180000) => seen[key] != null && now - seen[key] < ms;
