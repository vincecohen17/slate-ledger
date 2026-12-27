// node tests/node/nav_test.mjs : which nav item a route highlights, and which Bet tab a link opens
import assert from "node:assert/strict";
import { navOf, tabOf, slugOf, ledgerTab, ledgerSlug } from "../../site/js/nav.js";

const nav = { "": "today", today: "today", edges: "bet", bet: "bet", reports: "research", game: "research", final: "research", board: "research",
  live: "research", picks: "research", lab: "research", research: "research", ledger: "ledger", promos: "promos", whatever: "today" };
for (const [base, want] of Object.entries(nav)) assert.equal(navOf(base), want, `navOf(${JSON.stringify(base)})`);
assert.equal(navOf(undefined), "today");

const tabs = { arbs: "opps", opps: "opps", edges: "edges", take: "takes", takes: "takes", make: "makers", makers: "makers", teasers: "teasers", nope: "opps" };
for (const [slug, want] of Object.entries(tabs)) assert.equal(tabOf(slug), want, `tabOf(${JSON.stringify(slug)})`);
assert.equal(tabOf(undefined), "opps");
assert.equal(tabOf(""), "opps");
for (const t of ["opps", "live", "edges", "takes", "makers", "teasers"]) assert.equal(tabOf(slugOf(t)), t, `slugOf round trip ${t}`);
assert.equal(slugOf("opps"), "arbs");
assert.equal(tabOf("live"), "live"); assert.equal(slugOf("live"), "live");      // Bet > Live takes: #/bet/live
const lt = { bets: "mine", mine: "mine", wallet: "wallet", summary: "analysis", analysis: "analysis", picks: "ours", ours: "ours" };
for (const [slug, want] of Object.entries(lt)) assert.equal(ledgerTab(slug), want, `ledgerTab(${slug})`);
assert.equal(ledgerTab("nope"), null);          // unknown or missing: keep the tab that was open
assert.equal(ledgerTab(undefined), null);
for (const t of ["mine", "wallet", "analysis", "ours"]) assert.equal(ledgerTab(ledgerSlug(t)), t);
assert.equal(ledgerSlug("analysis"), "summary");
console.log("nav tests passed");
