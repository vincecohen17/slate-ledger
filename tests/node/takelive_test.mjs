// node tests/node/takelive_test.mjs : the Live takes page's rows, book levels and stake for an EV threshold (site/js/takelive.js)
import assert from "node:assert/strict";
import { levelsOf, stakeFor, liveRows, isNew } from "../../site/js/takelive.js";

const near = (a, b, tol = 1e-6) => assert.ok(Math.abs(a - b) < tol, `${a} vs ${b}`);
const soon = new Date(Date.now() + 6 * 3600e3).toISOString(), past = new Date(Date.now() - 3600e3).toISOString();
const e = (id, cost, fair, extra = {}) => ({ id, gameId: "g" + id, market: "player_points", side: "Over", point: 1.5, player: "Alder " + id, book: "prophetx",
  league: "NHL", cost, fair, edge: +(fair - cost).toFixed(4), fairWeight: 4, commence: soon, ...extra });

// levels: the book when it was read (best price first, bad rows dropped), else the one price with its size, else nothing
assert.deepEqual(levelsOf(e("a", 0.4, 0.5, { lv: [[0.45, 30], [0.4, 10], [1.2, 5], [0.5, 0]] })), [[0.4, 10], [0.45, 30]]);
assert.deepEqual(levelsOf(e("a", 0.4, 0.5, { avail: 12 })), [[0.4, 12]]);
assert.deepEqual(levelsOf(e("a", 0.4, 0.5, { avail: 0 })), []);
assert.deepEqual(levelsOf(e("a", 0.4, 0.5)), []);

// stake for a threshold: every level whose own price still clears it, the blended price over them, what that is worth
const lv = [[0.4, 10], [0.45, 30], [0.48, 100]];          // fair 0.5: EV 25%, 11.1%, 4.2%
let s = stakeFor(lv, 0.5, 0.05);
assert.equal(s.stake, 40); assert.equal(s.levels, 2);
near(s.cost, 40 / (10 / 0.4 + 30 / 0.45)); near(s.ev, 0.5 / s.cost - 1); near(s.exp, 40 * s.ev);
assert.equal(s.worst, 0.45);
s = stakeFor(lv, 0.5, 0.2);
assert.equal(s.stake, 10); assert.equal(s.levels, 1); near(s.ev, 0.25);
s = stakeFor(lv, 0.5, 0.3);                                 // nothing clears 30%
assert.equal(s.stake, 0); assert.equal(s.ev, null); assert.equal(s.exp, 0);
assert.equal(stakeFor(lv, 0.5, 0).stake, 140);              // 0% = everything at or under the fair
assert.equal(stakeFor([[0.55, 50]], 0.5, 0).stake, 0);      // a price past the fair is never part of it
assert.equal(stakeFor([], 0.5, 0.05).stake, 0);

// rows: exchange prices on games not started, fair from the market, thin and off-by-rule ones included
const all = [
  e("big", 0.40, 0.54, { avail: 0, muted: "Taking at ProphetX", policy: true }),                 // 14 pts, nothing behind it
  e("mid", 0.45, 0.50, { lv: [[0.45, 20], [0.48, 60]], book: "novig" }),                        // 5 pts, EV 11.1%; the next price 4.2%
  e("small", 0.49, 0.50, { avail: 500, book: "kalshi" }),                                       // 1 pt, EV 2%
  e("poly", 0.30, 0.36, { book: "polymarket_us" }),                                             // size not read
  e("book", 0.40, 0.50, { book: "bovada" }), e("pick", 0.40, 0.50, { pickem: true }), e("model", 0.40, 0.50, { model: true }),
  e("est", 0.40, 0.50, { est: true }), e("soft", 0.40, 0.50, { fairWeight: 1 }), e("started", 0.40, 0.50, { commence: past }),
  e("feed", 0.40, 0.70), e("live", 0.40, 0.50, { live: true }),
];
const F = { minEv: 0.05, sort: "edge", venue: "All", league: "All", minSize: 0, within: 0 };
let r = liveRows(all, F);
assert.deepEqual(r.rows.map((x) => x.id), ["big", "poly", "mid"]);       // biggest edge first; the 2% one is under the threshold
assert.equal(r.total, 4); assert.equal(r.hidden, 1);
const mid = r.rows.find((x) => x.id === "mid");
assert.equal(mid.fill.stake, 20); assert.equal(mid.sized, true); assert.equal(mid.levels.length, 2); near(mid.ev, 0.5 / 0.45 - 1);
assert.equal(r.rows[0].sized, false); assert.equal(r.rows[0].fill.stake, 0);
assert.equal(r.rows.find((x) => x.id === "poly").sized, false);
// a lower threshold lets more of the book in
assert.equal(liveRows(all, { ...F, minEv: 0.02 }).rows.find((x) => x.id === "mid").fill.stake, 80);
assert.deepEqual(liveRows(all, { ...F, minEv: 0.02 }).rows.map((x) => x.id), ["big", "poly", "mid", "small"]);
// only ones with money behind them; by venue; by what the stake is worth
assert.deepEqual(liveRows(all, { ...F, minSize: 10 }).rows.map((x) => x.id), ["mid"]);
assert.deepEqual(liveRows(all, { ...F, venue: "novig" }).rows.map((x) => x.id), ["mid"]);
assert.deepEqual(liveRows(all, { ...F, minEv: 0.02, sort: "exp" }).rows.map((x) => x.id), ["small", "mid", "big", "poly"]);
assert.deepEqual(liveRows(all, { ...F, sort: "ev" }).rows.map((x) => x.id), ["big", "poly", "mid"]);
assert.equal(liveRows(null, F).rows.length, 0);
assert.equal(liveRows(all, { ...F, sort: "nope" }).rows.length, 3);     // an unknown sort falls back

// Dec 27 (Vince: "most bets on that screen at like 0.01 of volume ... focus on picks that are starting soon"):
// a row is a bet only when the book holds real money at the EV bar, it is priced at what that money gets, and the default
// view is games starting soon
{
  const t0 = Date.now(), at = (h) => new Date(t0 + h * 3600e3).toISOString();
  const rows = [
    e("deep", 0.40, 0.50, { lv: [[0.40, 4], [0.45, 60], [0.49, 500]], commence: at(1) }),          // $64 at 5%+ EV
    e("thin", 0.38, 0.50, { lv: [[0.38, 3]], commence: at(1), book: "polymarket_us" }),            // a great price with $3 behind it
    e("unread", 0.40, 0.50, { commence: at(2), book: "polymarket_us" }),                           // book not read
    e("late", 0.40, 0.50, { lv: [[0.40, 200]], commence: at(9) }),                                  // real, but tonight
    e("soonest", 0.44, 0.50, { lv: [[0.44, 80]], commence: at(0.5), book: "kalshi" }),
    e("low", 0.49, 0.50, { lv: [[0.49, 900]], commence: at(1) }),                                  // under the EV bar
  ];
  const D = { minEv: 0.05, sort: "edge", venue: "All", league: "All" };                            // the defaults: $10+, within 3 h
  let r = liveRows(rows, D, t0);
  assert.deepEqual(r.rows.map((x) => x.id), ["soonest", "deep"]);      // by the edge the stake really gets: 6.0 pts against deep's blended 5.3
  assert.equal(r.thin, 2); assert.equal(r.later, 1); assert.equal(r.total, 6); assert.equal(r.hidden, 1);
  const deep = r.rows[1];
  assert.equal(deep.fill.stake, 64);                                                               // the price is what the $64 gets, not the $4 on top
  near(deep.cost, 64 / (4 / 0.40 + 60 / 0.45)); near(deep.edge, 0.5 - deep.cost); near(deep.ev, 0.5 / deep.cost - 1);
  assert.ok(deep.startsIn > 3500e3 && deep.startsIn < 3700e3);
  assert.deepEqual(liveRows(rows, { ...D, sort: "ev" }, t0).rows.map((x) => x.id), ["soonest", "deep"]);
  assert.deepEqual(liveRows(rows, { ...D, within: 0, sort: "soon" }, t0).rows.map((x) => x.id), ["soonest", "deep", "late"]);
  assert.deepEqual(liveRows(rows, { ...D, within: 0 }, t0).rows.map((x) => x.id), ["late", "soonest", "deep"]);
  assert.deepEqual(liveRows(rows, { ...D, within: 0.75 }, t0).rows.map((x) => x.id), ["soonest"]);
  assert.deepEqual(liveRows(rows, { ...D, minSize: 0 }, t0).rows.map((x) => x.id).sort(), ["deep", "soonest", "thin", "unread"]);
  assert.deepEqual(liveRows(rows, { ...D, minSize: 70 }, t0).rows.map((x) => x.id), ["soonest"]);
  assert.equal(liveRows(rows, { ...D, minSize: 70 }, t0).thin, 3);
  r = liveRows(rows, { ...D, venue: "kalshi" }, t0);                                                // the counts follow the venue filter
  assert.deepEqual(r.rows.map((x) => x.id), ["soonest"]); assert.equal(r.thin, 0); assert.equal(r.later, 0);
}

// new = first seen in the last few minutes (the page marks them)
const now = Date.now();
assert.equal(isNew({ a: now - 60e3 }, "a", now), true);
assert.equal(isNew({ a: now - 10 * 60e3 }, "a", now), false);
assert.equal(isNew({}, "a", now), false);
console.log("takelive ok");
