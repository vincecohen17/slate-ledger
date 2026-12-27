// node tests/node/fast_test.mjs : fast prices laid over the board, and bet-slip links built from a venue's own ids
import assert from "node:assert/strict";
import { fastKey, fastOk, applyEdges, applyOpps, slipLink, legEv, valueLeg, liveRef, mergeTakes } from "../../site/js/fast.js";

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
assert.equal(out[0].lv, undefined);                              // no book read for it: no levels
assert.deepEqual(applyEdges([e1], { at: T, q: { [fastKey(e1)]: { c: 0.5, am: 100, av: 24, e: 0.06, ev: 0.12, lv: [[0.5, 24], [0.52, 90]] } } })[0].lv, [[0.5, 24], [0.52, 90]]);   // the book's next prices ride along
assert.equal(applyEdges([e1], { at: T, q: { [fastKey(e1)]: { c: 0.56, am: -127, av: 10, e: 0.0, ev: 0 } } }).length, 0);   // edge gone
// the takes piece (the watcher's book reads while another writer keeps the main prices) is laid over the fast read
{
  const k1 = fastKey(e1), now = Date.parse(T) + 30000, TK = new Date(Date.parse(T) - 20000).toISOString();
  const box = { at: T, q: { [k1]: { c: 0.5, am: 100, av: 24, e: 0.06, ev: 0.12 }, other: { c: 0.4, am: 150 } } };
  const tk = { at: TK, q: { [k1]: { c: 0.5, am: 100, av: 24, e: 0.06, ev: 0.12, lv: [[0.5, 24.4], [0.52, 90]] }, pm: { c: 0.3, am: 233, av: 7, e: 0.05, lv: [[0.3, 7.1]] } } };
  const m = mergeTakes(box, tk, now);
  assert.deepEqual(m.q[k1].lv, [[0.5, 24.4], [0.52, 90]]);         // same top price: the book rides along
  assert.equal(m.q.pm.av, 7);                                      // a side the main read does not price: the takes piece prices it
  assert.equal(m.q.other.c, 0.4); assert.equal(m.at, T);
  assert.equal(box.q[k1].lv, undefined);                           // nothing mutated
  const moved = mergeTakes({ at: T, q: { [k1]: { c: 0.53, am: -113, av: 5, e: 0.03 } } }, tk, now);
  assert.equal(moved.q[k1].c, 0.53); assert.equal(moved.q[k1].lv, undefined);      // the newer read moved: its price, no stale book
  assert.equal(mergeTakes({ at: T, q: { [k1]: 0 } }, tk, now).q[k1], 0);            // gone stays gone
  assert.equal(mergeTakes(box, { ...tk, at: new Date(Date.parse(T) - 400000).toISOString() }, now), box);   // an old takes piece is ignored
  assert.equal(mergeTakes(box, null, now), box); assert.equal(mergeTakes(null, tk, now), null);
  // dust on top (Dec 27): the takes piece prices the row where the real money is and says what the raw top was (t0). The other
  // writer still prices that top, so the same book is matched on t0 and the real price, edge and size replace the top's
  const dusty = { at: TK, q: { [k1]: { c: 0.55, am: -122, av: 300, e: 0.01, ev: 0.018, t0: 0.5, lv: [[0.55, 300.2]] } } };
  const md = mergeTakes(box, dusty, now).q[k1];
  assert.deepEqual([md.c, md.am, md.av, md.e], [0.55, -122, 300, 0.01]); assert.deepEqual(md.lv, [[0.55, 300.2]]);
  assert.equal(mergeTakes({ at: T, q: { [k1]: { c: 0.53, am: -113, av: 5, e: 0.03 } } }, dusty, now).q[k1].c, 0.53);   // the top itself moved: the newer read stands
  // and a book that was read and holds under a dollar is not a bet anywhere on the site
  assert.equal(applyEdges([e1], { at: T, q: { [k1]: { c: 0.5, am: 100, av: 0, e: 0.06, ev: 0.12, lv: [[0.5, 0.01]] } } }).length, 0);
  assert.equal(applyEdges([e1], { at: T, q: { [k1]: { c: 0.5, am: 100, av: 0, e: 0.06, ev: 0.12 } } }).length, 1);   // size not read is not the same as no size
}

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
// a Polymarket leg whose size the engine had not read (Dec 27): once the fast read carries its dollars the doubt is gone, and with
// no other doubt the arb is confirmed; real money too thin stays unconfirmed and says how much fits
{
  const pa = { key: "k2", kind: "arb", profit: 0.04, stakes: [0.4, 0.6], confirmed: false, why: ["Polymarket US size not read yet: its top price can hold cents"],
    legs: [{ book: "novig", am: 150, dec: 2.5, avail: 500 }, { book: "polymarket_us", name: "Polymarket US", am: -138, dec: 1.7241 }] };
  const sized = applyOpps([pa], { at: T, q: { "k2#1": { c: 0.57, am: -133, av: 400, lv: [[0.57, 400]] } } })[0];
  assert.deepEqual(sized.why, []); assert.equal(sized.confirmed, true); assert.equal(sized.legs[1].avail, 400); assert.equal(sized.thin, false);
  const thin = applyOpps([pa], { at: T, q: { "k2#1": { c: 0.57, am: -133, av: 6, lv: [[0.57, 6]] } } })[0];
  assert.equal(thin.confirmed, false); assert.equal(thin.thin, true); assert.match(thin.why[0], /Polymarket US holds \$6/);
  const other = applyOpps([{ ...pa, why: [...pa.why, "seen on one pull so far"] }], { at: T, q: { "k2#1": { c: 0.57, am: -133, av: 400 } } })[0];
  assert.deepEqual(other.why, ["seen on one pull so far"]); assert.equal(other.confirmed, false);      // another doubt still stands
  const unread = applyOpps([pa], { at: T, q: { "k2#1": { c: 0.57, am: -133 } } })[0];
  assert.equal(unread.why.length, 1); assert.equal(unread.confirmed, false);                           // priced but still unsized: the doubt stays
  assert.equal(applyOpps([pa], { at: T, q: { "k2#1": { c: 0.62, am: -163, av: 400, t0: 0.57 } } }).length, 0);   // priced where the money is: no arb
}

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

// the minute scan's finds as arb cards (engine arbscan.py -> pre/arbfast): only fresh reads, games not started, and not a pair the
// board already lists; each is an arb the card code can draw, split and log
{
  const { scanOpps } = await import("../../site/js/fast.js");
  const now = Date.parse("2026-12-23T01:02:00Z");
  const arb = (k, over) => ({ k, kind: "arb", at: "2026-12-23T01:01:40Z", profit: 0.031, av: 180, both: false, gameId: "g1", league: "NBA", matchup: "Mavericks @ Warriors",
    commence: "2026-12-23T03:40:00Z", market: "player_points", point: 10.5, player: "Dan Gafford", stakes: [0.51, 0.49],
    legs: [{ book: "novig", name: "Novig", label: "Dan Gafford Over 10.5 points", side: "Over", point: 10.5, am: 102, dec: 2.02, cost: 0.495, exch: true, nid: "n-over", avail: 180, ...over },
           { book: "bovada", name: "Bovada", label: "Dan Gafford Under 10.5 points", side: "Under", point: 10.5, am: 111, dec: 2.105, cost: 0.475, vl: "https://www.bovada.lv/x" }] });
  const fastArbs = { at: "2026-12-23T01:01:40Z", by: "box", n: 300, arbs: [arb("a"), { ...arb("b"), commence: "2026-12-23T00:50:00Z" }, { ...arb("c"), player: "On The Board" }] };
  const board = [{ kind: "arb", gameId: "g1", market: "player_points", point: 10.5, player: "On The Board", legs: [{ book: "bovada" }, { book: "novig" }] }];
  const got = scanOpps(fastArbs, board, now);
  assert.equal(got.length, 1);
  const o = got[0];
  assert.equal(o.key, null); assert.equal(o.scan, true); assert.equal(o.kind, "arb"); assert.equal(o.confirmed, true);
  assert.equal(o.legs[0].book, "novig"); assert.equal(o.legs[0].age, 0); assert.equal(o.legs[1].age, null);
  assert.equal(o.at, "2026-12-23T01:01:40Z"); assert.ok(Math.abs(o.maxStake - 180 / 0.495 * 0.97) < 1);
  assert.match(o.why[0], /Bovada/);
  assert.deepEqual(scanOpps({ ...fastArbs, at: "2026-12-23T00:55:00Z" }, board, now), []);        // a read 7 minutes old: nothing shown
  assert.deepEqual(scanOpps(null, board, now), []);
  // Dec 23: the fast pass read Bovada's own page for this pair (leg own: true), so there is nothing to check first
  const mine = arb("o"); mine.player = "Own Page"; mine.legs[1].own = true;
  const g2 = scanOpps({ ...fastArbs, arbs: [mine] }, board, now);
  assert.equal(g2.length, 1); assert.equal(g2[0].legs[1].age, 0); assert.equal(g2[0].legs[1].own, true); assert.deepEqual(g2[0].why, []);
}
// an arb the watcher re-checked and alerted (pre/arbsent) is shown first with its re-check, in place of the board's unverified copy,
// while the scan still sees it crossing (or for its first 90 seconds); once the scan stops seeing it, it leaves
{
  const { scanMerge } = await import("../../site/js/fast.js");
  const now = Date.parse("2026-12-23T01:02:00Z");
  const base = { kind: "arb", profit: 0.031, av: 180, both: false, gameId: "g1", league: "NBA", matchup: "Mavericks @ Warriors", commence: "2026-12-23T03:40:00Z",
    market: "player_points", point: 10.5, player: "On The Board", stakes: [0.51, 0.49] };
  const legs = (dec2) => [{ book: "novig", name: "Novig", label: "Over", am: 102, dec: 2.02, exch: true, nid: "n", avail: 180 }, { book: "bovada", name: "Bovada", label: "Under", am: 111, dec: dec2 }];
  const af = { at: "2026-12-23T01:01:40Z", arbs: [{ ...base, k: "c", at: "2026-12-23T01:01:40Z", legs: legs(2.105) }] };
  const board = [{ kind: "arb", gameId: "g1", market: "player_points", point: 10.5, player: "On The Board", confirmed: false, legs: [{ book: "bovada" }, { book: "novig" }] },
                 { kind: "middle", gameId: "g9", legs: [{ book: "bovada" }, { book: "kalshi" }] }];
  const sent = { items: [{ ...base, k: "c", at: "2026-12-23T01:00:40Z", verified: { ok: true, at: "2026-12-23T01:00:50Z" }, legs: [legs(2.105)[0], { ...legs(2.15)[1], am: 115, age: 0 }] }] };
  assert.deepEqual(scanMerge(af, board, now, null).map((o) => o.kind + (o.scan ? "*" : "")), ["arb", "middle"]);      // not alerted: the board's own copy stands
  const m = scanMerge(af, board, now, sent);
  assert.deepEqual(m.map((o) => o.kind + (o.scan ? "*" : "")), ["arb*", "middle"]);
  assert.deepEqual(m[0].verified, sent.items[0].verified); assert.equal(m[0].legs[1].dec, 2.15); assert.equal(m[0].legs[1].age, 0); assert.deepEqual(m[0].why, []);
  assert.ok(Math.abs(m[0].profit - (1 / (1 / 2.02 + 1 / 2.15) - 1)) < 1e-3);
  const gone = { at: "2026-12-23T01:04:40Z", arbs: [] };
  assert.deepEqual(scanMerge(gone, board, Date.parse("2026-12-23T01:05:00Z"), sent).map((o) => o.kind + (o.scan ? "*" : "")), ["arb", "middle"]);
}
// an arb that passed its live re-check counts as confirmed on the site even while the market is moving (it is alerted too);
// any other doubt keeps it under Unverified
{
  const { liftMoving } = await import("../../site/js/fast.js");
  const mv = "market on the move (main number moved (8.5 / 9.5) in the last 45 min): prices likely changed";
  const got = liftMoving([{ id: 1, confirmed: false, verified: { ok: true }, why: [mv] }, { id: 2, confirmed: false, verified: { ok: true }, why: [mv, "FanDuel Predicts price is borrowed"] },
    { id: 3, confirmed: false, verified: { ok: false }, why: [mv] }, { id: 4, confirmed: true, why: [] }, { id: 5, confirmed: false, why: [mv] }]);
  assert.deepEqual(got.map((o) => !!o.confirmed), [true, false, false, true, false]);
  assert.equal(got[0].why.length, 1); assert.equal(got[0].moving, true);
}
// a passed re-check says where each sportsbook price came from: the book's own page, or the feed's copy (check it first)
{
  const { verNote } = await import("../../site/js/fast.js");
  const legs = [{ name: "Novig", exch: true }, { name: "Bovada", exch: false }];
  const own = verNote({ legs, verified: { ok: true, legs: [{}, { own: true }] } });
  assert.deepEqual([own.own, own.feed], [["Bovada"], []]); assert.equal(own.text, "Bovada read from its own page");
  const feed = verNote({ legs, verified: { ok: true, legs: [{}, { bookAge: 1 }] } });
  assert.deepEqual(feed.feed, ["Bovada"]); assert.ok(feed.text.includes("feed's copy") && feed.text.includes("check it in the app first"));
  assert.equal(verNote({ legs: [legs[0], legs[0]], verified: { ok: true, legs: [{}, {}] } }).text, "");       // two exchanges: nothing to add
  assert.equal(verNote({ legs, verified: { ok: false, legs: [] } }).text, ""); assert.equal(verNote(null).text, "");
}
// a leg read from the sportsbook's page says which of its markets the price is from
{
  const { bookWhere } = await import("../../site/js/fast.js");
  assert.equal(bookWhere({ bvg: "Passing Props", bvm: "Alternate Passing Touchdowns - J Q (BUF)", bvo: "To Record 2+ Passing Touchdowns" }),
    "Passing Props \u203a Alternate Passing Touchdowns - J Q (BUF) \u203a To Record 2+ Passing Touchdowns");
  assert.equal(bookWhere({ bvm: "Total Assists - A (DEN)", bvo: "Under" }), "Total Assists - A (DEN) \u203a Under");
  assert.equal(bookWhere({ bvo: "Under" }), ""); assert.equal(bookWhere(null), "");
}
console.log("fast scan ok");
