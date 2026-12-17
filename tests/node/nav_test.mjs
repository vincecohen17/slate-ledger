// node tests/node/nav_test.mjs : which nav item a route highlights, and which Bet tab a link opens
import assert from "node:assert/strict";
import { navOf, tabOf, slugOf } from "../../site/js/nav.js";

const nav = { "": "today", today: "today", edges: "bet", bet: "bet", reports: "research", game: "research", final: "research", board: "research",
  live: "research", picks: "research", lab: "research", research: "research", ledger: "ledger", promos: "promos", whatever: "today" };
for (const [base, want] of Object.entries(nav)) assert.equal(navOf(base), want, `navOf(${JSON.stringify(base)})`);
assert.equal(navOf(undefined), "today");

const tabs = { arbs: "opps", opps: "opps", edges: "edges", take: "takes", takes: "takes", make: "makers", makers: "makers", teasers: "teasers", nope: "opps" };
for (const [slug, want] of Object.entries(tabs)) assert.equal(tabOf(slug), want, `tabOf(${JSON.stringify(slug)})`);
assert.equal(tabOf(undefined), "opps");
assert.equal(tabOf(""), "opps");
for (const t of ["opps", "edges", "takes", "makers", "teasers"]) assert.equal(tabOf(slugOf(t)), t, `slugOf round trip ${t}`);
assert.equal(slugOf("opps"), "arbs");
console.log("nav tests passed");
