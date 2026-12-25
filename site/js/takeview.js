// The Take tab's sort and filters (Dec 25, Vince: "sort primarily by edge % and add filters for price so I can find
// reasonable 5% edges easily"). No imports, so Node can test it: node tests/node/takes_test.mjs.
// edge = fair - all-in cost, in points of chance (the number the edge rules use: "Exchange take under 5%");
// EV = edge / cost, the return per $1; worth = EV x the dollars on offer (capped at $1k).
export const costOf = (e) => e.cost ?? (e.am > 0 ? 100 / (e.am + 100) : -e.am / (-e.am + 100));
export const evOf = (e) => e.ev ?? e.edge / costOf(e);
export const worth = (e) => (e.avail != null ? evOf(e) * Math.min(e.avail, 1000) : null);
export const isLine = (e) => !/^(player|batter|pitcher)_/.test(e.market || "");

// price bands on the all-in cost (what a winning $1 contract costs): lo <= cost < hi
export const PRICES = [
  { key: "any", label: "Any price", lo: 0, hi: 1.01 },
  { key: "mid", label: "-400 to +400", lo: 0.2, hi: 0.8 },
  { key: "even", label: "-200 to +200", lo: 1 / 3, hi: 2 / 3 + 1e-9 },
  { key: "fav", label: "Favorites (-150 or shorter)", lo: 0.6, hi: 1.01 },
  { key: "dog", label: "Underdogs (+100 to +400)", lo: 0.2, hi: 0.5 + 1e-9 },
  { key: "long", label: "Longshots (past +400)", lo: 0, hi: 0.2 },
];
const SORTS = {
  edge: (a, b) => b.edge - a.edge || evOf(b) - evOf(a),
  ev: (a, b) => evOf(b) - evOf(a) || b.edge - a.edge,
  dollars: (a, b) => (worth(b) ?? -1) - (worth(a) ?? -1) || b.edge - a.edge,
};

// all = the tab's candidates (takeItems); f = its filter state. -> { items (sorted), hidden (cut by the filters) }
export function takeView(all, f) {
  const band = PRICES.find((p) => p.key === f.price) || PRICES[0];
  const items = all.filter((e) => {
    const c = costOf(e);
    return (f.venue === "All" || e.book === f.venue) && (f.league === "All" || e.league === f.league) &&
      (f.kind === "All" || (f.kind === "Lines" ? isLine(e) : !isLine(e))) &&
      e.edge >= (f.min || 0) - 1e-9 && c >= band.lo && c < band.hi && !(f.hideLosing && e.muted && !e.policy);
  }).sort(SORTS[f.sort] || SORTS.edge);
  return { items, hidden: all.length - items.length };
}
