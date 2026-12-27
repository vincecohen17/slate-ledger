// Where each route lives in the five-item navigation, and which Bet tab a link opens. No imports: Node tests load it.
const NAV = { "": "today", today: "today", bet: "bet", edges: "bet", promos: "promos", ledger: "ledger",
  research: "research", board: "research", live: "research", picks: "research", lab: "research", reports: "research", game: "research", final: "research" };
export const navOf = (base) => NAV[base || ""] || "today";

// Bet tabs: the link's word -> the tab's key in views/edges.js (old keys still open their tab)
const TAB = { arbs: "opps", opps: "opps", live: "live", edges: "edges", take: "takes", takes: "takes", make: "makers", makers: "makers", teasers: "teasers" };
const SLUG = { opps: "arbs", live: "live", edges: "edges", takes: "take", makers: "make", teasers: "teasers" };
export const tabOf = (slug) => TAB[slug || ""] || "opps";
export const slugOf = (tab) => SLUG[tab] || "arbs";

// Ledger tabs: #/ledger/bets | wallet | summary | picks (null = no tab named: keep the one that was open)
const LTAB = { bets: "mine", mine: "mine", wallet: "wallet", summary: "analysis", analysis: "analysis", picks: "ours", ours: "ours" };
const LSLUG = { mine: "bets", wallet: "wallet", analysis: "summary", ours: "picks" };
export const ledgerTab = (slug) => LTAB[slug || ""] || null;
export const ledgerSlug = (tab) => LSLUG[tab] || "bets";
