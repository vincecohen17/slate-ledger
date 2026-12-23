// node tests/node/pjmath_test.mjs : the arithmetic shown under each open bet on the projected-profit card
import assert from "node:assert/strict";
import { betMath, srcWords, firstStart, byFirstStart } from "../../site/js/pjmath.js";

const usd = (x) => `${x < 0 ? "-" : ""}$${Math.abs(x).toFixed(2)}`;
// a single: $87.43 at +145 (2.45x) wins $126.77; fair 46.3% when logged, 50% now
let m = betMath({ p: 0.5, was: 0.4625, win: 126.77, lose: -87.43, legs: [{ p: 0.5, src: "now" }] }, usd);
assert.ok(Math.abs(m.be - 0.4082) < 1e-4);                       // 87.43 / (87.43 + 126.77)
assert.ok(Math.abs(m.ev - 19.67) < 0.005);
assert.ok(Math.abs(m.value - 0.225) < 1e-3);                     // 19.67 / 87.43
const by = Object.fromEntries(m.rows.map((r) => [r.k, r]));
assert.equal(by["Break-even"].v, "40.8%");
assert.equal(by["Fair when logged"].v, "46.3%");
assert.match(by["Fair when logged"].n, /\+5\.4 pts over break-even/);
assert.equal(by["Fair now"].v, "50.0%");
assert.match(by["Fair now"].n, /sharp books right now/);
assert.equal(by["Expected"].v, "$19.67");
assert.equal(by["Expected"].n, "50.0% × $126.77 + 50.0% × -$87.43");
assert.equal(by["Value now"].v, "+22.5%");
// a parlay: legs multiply; a pushed leg drops out
m = betMath({ p: 0.3, win: 50, lose: -10, legs: [{ label: "A", p: 0.6, src: "live" }, { label: "B", p: 0.5, src: "now", est: true }, { label: "C", p: 0.5, src: "final" }] }, usd);
assert.deepEqual(m.rows.filter((r) => r.leg).map((r) => r.v), ["60.0%", "50.0%", "push"]);
assert.equal(m.rows.find((r) => r.k === "All legs").n, "60.0% × 50.0%");
assert.ok(Math.abs(m.ev - 8) < 1e-9);
// a bonus bet loses nothing: break-even 0
m = betMath({ p: 0.4, win: 20, lose: 0, legs: [{ p: 0.4, src: "when logged" }] }, usd);
assert.equal(m.be, 0); assert.equal(m.value, null);
assert.match(srcWords({ src: "his last games", est: true }), /estimate/);
assert.match(srcWords({ src: "live", held: true }), /last live reading/);
// order on the projected-profit card: by each bet's earliest leg (Dec 22). A parlay logged with its last game's start, or with
// no start of its own, still sorts by the leg that starts first; a leg with no start falls back to its game's
const games = { g9: "2026-12-23T03:40:00Z" }, startOf = (id) => games[id];
const late = { id: "late", commence: "2026-12-23T03:40:00Z", legs: [{ commence: "2026-12-23T03:40:00Z" }] };
const parlay = { id: "parlay", commence: "2026-12-23T03:40:00Z", legs: [{ commence: "2026-12-23T03:40:00Z" }, { commence: "2026-12-23T00:10:00Z" }] };
const mid = { id: "mid", legs: [{ gameId: "g9" }, { commence: "2026-12-23T01:08:00Z" }] };
const single = { id: "single", commence: "2026-12-23T00:07:00Z" };
const none = { id: "none" };
assert.equal(firstStart(parlay, startOf), "2026-12-23T00:10:00Z");
assert.equal(firstStart(mid, startOf), "2026-12-23T01:08:00Z");
assert.equal(firstStart({ legs: [{ gameId: "g9" }] }, startOf), "2026-12-23T03:40:00Z");
assert.equal(firstStart(none, startOf), "");
assert.deepEqual([late, none, parlay, mid, single].sort(byFirstStart(startOf)).map((b) => b.id), ["single", "parlay", "mid", "late", "none"]);
console.log("pjmath ok");
