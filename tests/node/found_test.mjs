import assert from "node:assert/strict";
import { foundList, foundState, matchWallet, walletEntry, skipWith, foundId } from "../../site/js/found.js";

const dep = { id: "a-1", box: "a", kind: "deposit", venue: "pick6", at: "2026-12-17T23:57:17Z", amount: 75, subject: "Your deposit confirmation is inside." };
const promo = { id: "a-2", box: "a", kind: "promo", venue: "polymarket_us", at: "2026-12-17T20:09:00Z", text: "Deposit $50 get $10 bonus" };
const accountOf = (v) => (v === "pick6" ? "draftkings" : v);

// a deposit logged by hand at the app that shares the wallet, the same day: already there
const hand = { id: "mwcldk", venue: "draftkings", type: "deposit", amount: 75, at: "2026-12-17T23:50:00Z" };
assert.equal(matchWallet(dep, [hand], accountOf)?.id, "mwcldk");
assert.equal(foundState(dep, { wallet: [hand], accountOf }), "match");
// not a match: another amount, another kind, two days away, another app
assert.equal(matchWallet(dep, [{ ...hand, amount: 50 }], accountOf), null);
assert.equal(matchWallet(dep, [{ ...hand, type: "withdrawal" }], accountOf), null);
assert.equal(matchWallet(dep, [{ ...hand, at: "2026-12-15T10:00:00Z" }], accountOf), null);
assert.equal(matchWallet(dep, [{ ...hand, venue: "novig" }], accountOf), null);
assert.equal(foundState(dep, { wallet: [], accountOf }), "new");

// logging it writes one entry with the email's time and amount, and the item then reads as saved
const w = walletEntry(dep);
assert.deepEqual({ id: w.id, venue: w.venue, type: w.type, amount: w.amount, at: w.at, fromEmail: w.fromEmail }, { id: "em-a-1", venue: "pick6", type: "deposit", amount: 75, at: dep.at, fromEmail: "a-1" });
assert.equal(foundState(dep, { wallet: [w], accountOf }), "saved");
assert.equal(walletEntry({ ...dep, kind: "bonus", asCash: true }).asCash, true);
assert.equal(walletEntry(dep).asCash, undefined);

// promos: new until a promo carries the email's id; a dismissed one is skipped
assert.equal(foundState(promo, {}), "new");
assert.equal(foundState(promo, { promos: [{ id: "x", fromEmail: "a-2" }] }), "saved");
assert.equal(foundState(promo, { promos: [{ id: foundId(promo) }] }), "saved");
assert.equal(foundState(promo, { skip: { "a-2": 1 } }), "skipped");
assert.equal(foundState(dep, { skip: { "a-1": 1 }, accountOf }), "skipped");

const L = foundList({ at: "2026-12-18T04:00:00Z", boxes: { a: "ok" }, items: [dep, promo] }, { wallet: [hand], accountOf });
assert.deepEqual(L.todo.map((x) => x.id), ["a-2"]);
assert.deepEqual(L.done.map((x) => [x.id, x.state]), [["a-1", "match"]]);
assert.deepEqual(foundList(null).todo, []);

// the skip map keeps only ids still on the list
assert.deepEqual(skipWith({ old: 1, "a-1": 1 }, "a-2", { items: [dep, promo] }), { "a-1": 1, "a-2": 1 });
console.log("found: all tests passed");
