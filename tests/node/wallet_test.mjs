// node tests/node/wallet_test.mjs : automatic check-ins from the apps' own APIs (engine acctsync.py)
import assert from "node:assert/strict";
import { register } from "node:module";
register("./stub_hooks.mjs", import.meta.url);
const { S } = await import("./stub_store.mjs");
const { venueState } = await import("../../site/js/wallet.js");

const put = (...es) => { S.wallet.clear(); for (const e of es) S.wallet.set(e.id, e); };
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} vs ${b}`);

// a hand check-in with bonus, then a cash-only automatic one: cash follows the app, the bonus balance is left alone
put({ id: "1", venue: "polymarket_us", type: "balance", cash: 20, bonus: 10, at: "2026-12-17T10:00:00Z" },
    { id: "auto-polymarket_us-2026-12-17", venue: "polymarket_us", type: "balance", cash: 32.5, bonus: null, auto: true, at: "2026-12-17T20:00:00Z" });
let w = venueState("polymarket_us", Date.parse("2026-12-18T00:00:00Z"));
near(w.cash, 32.5); near(w.bonus, 10); near(w.unacc, 12.5); near(w.unaccBonus, 0);

// the same check-in typed by hand with no bonus figure still zeroes the bonus, as before
put({ id: "1", venue: "polymarket_us", type: "balance", cash: 20, bonus: 10, at: "2026-12-17T10:00:00Z" },
    { id: "2", venue: "polymarket_us", type: "balance", cash: 32.5, bonus: 0, at: "2026-12-17T20:00:00Z" });
w = venueState("polymarket_us", Date.parse("2026-12-18T00:00:00Z"));
near(w.bonus, 0); near(w.unaccBonus, -10);

// a deposit logged later with its real (earlier) time is absorbed: the automatic check-in then matches the ledger
put({ id: "1", venue: "kalshi", type: "balance", cash: 5, bonus: 0, at: "2026-12-17T10:00:00Z" },
    { id: "d", venue: "kalshi", type: "deposit", amount: 50, at: "2026-12-17T18:00:00Z" },
    { id: "auto-kalshi-2026-12-17", venue: "kalshi", type: "balance", cash: 55, bonus: null, auto: true, at: "2026-12-17T20:00:00Z" });
w = venueState("kalshi", Date.parse("2026-12-18T00:00:00Z"));
near(w.cash, 55); near(w.unacc, 0); near(w.dep, 50);

// an automatic check-in as the first entry starts tracking
put({ id: "auto-novig-2026-12-17", venue: "novig", type: "balance", cash: 80, bonus: null, auto: true, at: "2026-12-17T20:00:00Z" });
w = venueState("novig", Date.parse("2026-12-18T00:00:00Z"));
assert.equal(w.tracked, true); near(w.opening, 80); near(w.cash, 80); near(w.bonus, 0);
console.log("wallet: all tests passed");
