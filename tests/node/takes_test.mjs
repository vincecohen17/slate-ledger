// node tests/node/takes_test.mjs : the Take tab's sort and filters (site/js/takeview.js)
import assert from "node:assert/strict";
import { takeView, PRICES, costOf, evOf } from "../../site/js/takeview.js";

const e = (id, am, edge, avail, extra = {}) => ({ id, am, edge, avail, book: "novig", league: "NBA", market: "player_points", ...extra });
const all = [
  e("a", -110, 0.03, 500),              // 52.4c, small edge, big size
  e("b", +120, 0.06, 40),               // 45.5c
  e("c", +900, 0.09, 20),               // 10c longshot, biggest edge
  e("d", -600, 0.055, 300),             // 85.7c heavy favorite
  e("f", +250, 0.052, null, { book: "kalshi", league: "NFL", market: "spreads" }),   // 28.6c, no size
];
const base = { venue: "All", league: "All", kind: "All", min: 0, sort: "edge", price: "any", hideLosing: false };
const ids = (v) => v.items.map((x) => x.id).join("");

// sort: edge % first by default; EV % and expected $ still there
assert.equal(ids(takeView(all, base)), "cbdfa");
assert.equal(ids(takeView(all, { ...base, sort: "dollars" })).slice(0, 2), "ad");       // $ expected: size matters
assert.equal(takeView(all, { ...base, sort: "ev" }).items[0].id, "c");                 // EV % = edge / cost: the longshot
// the minimum is on edge points, not EV
assert.equal(ids(takeView(all, { ...base, min: 0.05 })), "cbdf");
assert.equal(takeView(all, { ...base, min: 0.05 }).hidden, 1);
// price bands by the all-in cost
assert.equal(ids(takeView(all, { ...base, price: "mid" })), "bfa");                    // -400 to +400: 20c to 80c
assert.equal(ids(takeView(all, { ...base, price: "even" })), "ba");                    // -200 to +200
assert.equal(ids(takeView(all, { ...base, price: "fav" })), "d");                      // -150 or shorter
assert.equal(ids(takeView(all, { ...base, price: "dog" })), "bf");                     // +100 to +400
assert.equal(ids(takeView(all, { ...base, price: "long" })), "c");                     // longer than +400
assert.equal(ids(takeView(all, { ...base, price: "mid", min: 0.05 })), "bf");          // the reasonable 5% edges
// the other filters still work, and every band has a label with the three price formats' anchor (American)
assert.equal(ids(takeView(all, { ...base, venue: "kalshi" })), "f");
assert.equal(ids(takeView(all, { ...base, kind: "Lines" })), "f");
assert.equal(ids(takeView(all, { ...base, hideLosing: true })), "cbdfa");
assert.equal(ids(takeView([...all, e("m", 100, 0.2, 5, { muted: "loses" })], { ...base, hideLosing: true })), "cbdfa");
assert.ok(PRICES.every((p) => p.key && p.label));
assert.ok(Math.abs(costOf({ am: -110 }) - 0.5238) < 1e-3 && Math.abs(costOf({ am: 120, cost: 0.47 }) - 0.47) < 1e-9);
assert.ok(Math.abs(evOf({ am: 100, edge: 0.05 }) - 0.1) < 1e-9);
// an unknown band or sort key falls back instead of hiding everything
assert.equal(takeView(all, { ...base, price: "nope", sort: "nope" }).items.length, 5);
console.log("takes tests passed");
