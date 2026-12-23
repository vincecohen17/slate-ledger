// node tests/node/fast_test.mjs : fast prices laid over the board, and bet-slip links built from a venue's own ids
import assert from "node:assert/strict";
import { fastKey, fastOk, applyEdges, applyOpps, slipLink, legEv, valueLeg, liveRef } from "../../site/js/fast.js";

const T = "2026-12-17T20:00:00Z", now = Date.parse(T) + 30000;
const e1 = { gameId: "g2", market: "player_points", side: "Over", point: 20.5, player: "P", book: "novig", am: -110, cost: 0.53, fair: 0.56, edge: 0.03, avail: 80 };
const e2 = { gameId: "g1", market: "spreads", side: "A", point: -3, book: "kalshi", am: 120, cost: 0.46, fair: 0.5, edge: 0.04 };
const e3 = { gameId: "g3", market: "h2h", side: "A", point: null, book: "bovada", am: 150, cost: 0.4, fair: 0.45, edge: 0.05 };
assert.equal(fastKey(e1), "g2|player_points|Over|20.5|P|novig");
assert.equal(fastKey(e2), "g1|spreads|A|-3||kalshi");            // the engine writes -3.0 as "-3" too
assert.equal(fastKey(e3), "g3|h2h|A|||bovada");

const fast = { at: T, q: { [fastKey(e1)]: { c: 0.5, am: 100, av: 240, e: 0.06, ev: 0.12 }, [fastKey(e2)]: 0 } };
assert.equal(fastOk(fast, "2026-12-17T19:58:00Z", now), true);
assert.equal(fastOk(fast, "2026-12-17T20:00:10Z", now), false);  // the board was built after this read
assert.equal(fastOk(fast, "2026-12-17T19:58:00Z", now + 200000), false);   // over 3 minutes old
assert.equal(fastOk(null, T, now), false);

const out = applyEdges([e1, e2, e3], fast);
assert.equal(out.length, 2);                                     // the Kalshi side is no longer offered
assert.deepEqual([out[0].am, out[0].cost, out[0].edge, out[0].avail, out[0].fastAt], [100, 0.5, 0.06, 240, T]);
assert.equal(out[0].was.am, -110);
assert.equal(out[1], e3);                                        // untouched rows are the same objects
assert.equal(e1.am, -110);                                       // the board's own row is not changed
assert.equal(applyEdges([e1], { at: T, q: { [fastKey(e1)]: { c: 0.56, am: -127, av: 10, e: 0.0, ev: 0 } } }).length, 0);   // edge gone

const arb = { key: "k1", kind: "arb", profit: 0.035, stakes: [0.38, 0.62], maxStake: 100,
  legs: [{ book: "bovada", am: 175, dec: 2.75 }, { book: "novig", am: -147, dec: 1.6807, avail: 80 }] };
const a2 = applyOpps([arb], { at: T, q: { "k1#1": { c: 0.61, am: -156, av: 300 } } })[0];
const S = 1 / 2.75 + 0.61;
assert.ok(Math.abs(a2.profit - (1 / S - 1)) < 1e-4 && Math.abs(a2.stakes[1] - 0.61 / S) < 1e-4, JSON.stringify(a2));
assert.equal(a2.legs[1].am, -156); assert.equal(a2.legs[1].direct, true); assert.equal(a2.legs[1].age, 0);
assert.ok(Math.abs(a2.maxStake - (300 / 0.61) * S) < 0.5);
assert.equal(applyOpps([arb], { at: T, q: { "k1#1": { c: 0.66, am: -194, av: 300 } } }).length, 0);     // no longer an arb
assert.equal(applyOpps([arb], { at: T, q: { "k1#1": 0 } }).length, 0);
assert.equal(applyOpps([arb], { at: T, q: {} })[0], arb);

// bet-slip links: the venue's own ids, the stake filled in where the venue takes one
assert.equal(slipLink({ book: "novig", nid: "abc" }, 51.93), "https://novig.com/events/abc/oddsapi/51.93");
assert.equal(slipLink({ book: "novig", nid: "abc" }), "https://novig.com/events/abc/oddsapi/0");
assert.equal(slipLink({ book: "prophetx", lid: "L9" }), "https://www.prophetx.co/?action=addtobetslip&lineID=L9&currency=cash");
assert.equal(slipLink({ book: "prophetx", lid: "L9" }, 0, true), "https://prophetx.onelink.me/E5Yi?action=addtobetslip&lineID=L9&currency=cash");      // on a phone: its app link
assert.equal(slipLink({ book: "novig", nid: "N1" }, 25, true), "https://go.novig.co/JHQQ?deep_link_value=events%2FN1%2Foddsapi%2F25");      // on a phone: its app link
assert.equal(slipLink({ book: "novig", nid: "N1" }, 25), "https://novig.com/events/N1/oddsapi/25");
assert.equal(slipLink({ book: "kalshi", kt: "KXNBA1H-26DEC17ATLDEN-ATL:yes", vl: "https://kalshi.com/markets/KXNBAGAME/professional-basketball-game/KXNBAGAME-26DEC17ATLDEN" }),
  "https://kalshi.com/markets/KXNBA1H/professional-basketball-game/KXNBA1H-26DEC17ATLDEN?marketTicker=KXNBA1H-26DEC17ATLDEN-ATL&orderSide=yes");
assert.equal(slipLink({ book: "kalshi", kt: "KXNBA1H-26DEC17ATLDEN-ATL:no" }), null);        // no game page to take the path from
assert.equal(slipLink({ book: "prizepicks", pp: "18247177-o-2.5" }), "https://app.prizepicks.com/?projections=18247177-o-2.5");
assert.equal(slipLink({ book: "prizepicks" }), null);
assert.equal(slipLink({ book: "bovada", vl: "https://www.bovada.lv/sports/x" }), null);       // game page only: not a slip
// each arb leg's own EV at our fair, so a pair whose value sits on one side can be bet one-sided
assert.ok(Math.abs(legEv({ fair: 0.5375, dec: 1.8752 }) - 0.0079) < 1e-4);
assert.ok(Math.abs(legEv({ fair: 0.4625, dec: 2.45 }) - 0.1331) < 1e-4);
assert.equal(legEv({ dec: 2 }), null); assert.equal(legEv({ fair: 0.5 }), null);
assert.equal(valueLeg([{ fair: 0.5375, dec: 1.8752 }, { fair: 0.4625, dec: 2.45 }]), 1);      // only the second clears 2%
assert.equal(valueLeg([{ fair: 0.52, dec: 2.0 }, { fair: 0.48, dec: 2.2 }]), -1);              // both have value: no single side
assert.equal(valueLeg([{ fair: 0.5, dec: 1.95 }, { fair: 0.5, dec: 2.02 }]), -1);              // neither clears 2%
assert.equal(valueLeg([{ dec: 2 }, { fair: 0.6, dec: 2 }]), 1);
// live rows (Dec 22): the best venue's own ids come off that venue's quote on the live line, its game page off the game's links,
// so a live price opens the same slip a pre-game edge does
const liveLine = { bestVenue: { "Los Angeles Kings": { book: "novig", name: "Novig", am: 240 }, "Minnesota Wild": { book: "bovada", name: "Bovada", am: -300 } },
  quotes: [{ book: "novig", prices: { "Los Angeles Kings": { nid: "out-1", am: 240 }, "Minnesota Wild": { nid: "out-2" } } }, { book: "bovada", prices: { "Minnesota Wild": { am: -300 } } }] };
const lk = { bovada: "https://www.bovada.lv/sports/hockey/nhl/x", novig: "https://novig.com/events/ev-1" };
const kr = liveRef(liveLine, "Los Angeles Kings", lk);
assert.deepEqual(kr, { book: "novig", bookName: "Novig", nid: "out-1", vl: "https://novig.com/events/ev-1" });
assert.equal(slipLink(kr, 0, false), "https://novig.com/events/out-1/oddsapi/0");
const wr = liveRef(liveLine, "Minnesota Wild", lk);
assert.equal(wr.vl, lk.bovada); assert.equal(slipLink(wr, 0, false), null);          // a game page only
assert.equal(liveRef(liveLine, "Draw", lk), null); assert.equal(liveRef(null, "x", lk), null);
assert.equal(liveRef(liveLine, "Los Angeles Kings", null).vl, null);
console.log("fast tests passed");
