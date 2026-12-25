// node tests/node/pjview_test.mjs : the projected-profit card's views (units, swing, sections). Invented bets only.
import assert from "node:assert/strict";
import { unitsOf, sections, barOf, scaleOf, picksOf, trackOf } from "../../site/js/pjview.js";
import { lastStart } from "../../site/js/pjmath.js";

const near = (a, b, tol = 1e-6) => assert.ok(Math.abs(a - b) < tol, `${a} vs ${b}`);
const row = (id, win, lose, p, extra = {}) => ({ b: { id, label: `Bet ${id}`, stake: -lose || 5, ...extra.b }, p, win, lose, ev: p == null ? 0 : p * win + (1 - p) * lose, srcs: [], ...extra });
const M = { a: { day: "2026-01-02", start: "2026-01-02T18:00:00Z", games: ["g1"] }, b: { day: "2026-01-01", start: "2026-01-01T20:00:00Z", games: ["g2"] },
  c: { day: "2026-01-01", start: "2026-01-01T18:00:00Z", games: ["g2"] }, d: { day: "", start: "", games: [] },
  e: { day: "2026-01-02", start: "2026-01-01T19:00:00Z", games: ["g2", "g1"] }, m1: { day: "2026-01-02", start: "2026-01-02T21:30:00Z", games: ["g3"] },
  m2: { day: "2026-01-02", start: "2026-01-02T21:30:00Z", games: ["g3"] }, k1: { day: "2026-01-03", start: "2026-01-03T01:00:00Z", games: ["g4"] },
  k2: { day: "2026-01-03", start: "2026-01-03T01:00:00Z", games: ["g4"] }, f: { day: "2026-01-01", start: "2026-01-01T17:00:00Z", games: ["g2"] } };
const meta = (b) => M[b.id];

// single bets
const a = row("a", 20, -10, 0.4), b = row("b", 5, -50, 0.9), c = row("c", 30, -5, 0.2), d = row("d", 8, -8, 0.5);
const e = row("e", 100, -10, 0.1);                                   // a parlay across two games
const f = row("f", 15, 0, 0.5);                                      // a free bet: nothing of his at risk
const push = { ...row("c", 0, 0, null), push: true }, unknown = row("d", 8, -8, null);
let U = unitsOf([a, b, f, push, unknown], meta);
assert.equal(U.length, 5);
near(U[0].swing, 30); near(U[0].worst, -10); near(U[0].best, 20); assert.equal(U[0].kind, "bet"); assert.equal(U[0].locked, false);
near(U[1].swing, 55);
near(U[2].swing, 15); near(U[2].worst, 0);
near(U[3].swing, 0); near(U[4].swing, 0);                            // a push, and a bet with no chance: listed, no swing
assert.ok(U.every((u) => Number.isFinite(u.swing) && Number.isFinite(u.ev)));

// a no-risk middle: two bets on one number, one unit; the both-win result (2%) is "also", not the swing
const mid = { name: "Runner rush yards", regions: [{ p: 0.49, pay: 1.48, label: "under 20.5" }, { p: 0.02, pay: 102.98, label: "20.5 to 21.5" }, { p: 0.49, pay: 1.5, label: "over 21.5" }] };
const m1 = row("m1", 51.98, -49.5, 0.51, { b: { stake: 49.5 } }), m2 = row("m2", 51, -50.5, 0.51, { b: { stake: 50.5 } });
mid.rows = [m1, m2]; m1.link = mid; m2.link = mid;
// an arb that did not lock: +6.18 one way, -30.36 the other
const kw = { name: "Guard points", regions: [{ p: 0.52, pay: 6.18, label: "under 9.5" }, { p: 0.48, pay: -30.36, label: "over 9.5" }] };
const k1 = row("k1", 55.41, -50.37, 0.52), k2 = row("k2", 20.01, -49.23, 0.48);
kw.rows = [k1, k2]; k1.link = kw; k2.link = kw;
U = unitsOf([a, m1, m2, k1, k2], meta);
assert.equal(U.length, 3);
const g = U[1];
assert.equal(g.kind, "group"); assert.equal(g.rows.length, 2); assert.equal(g.name, "Runner rush yards");
near(g.worst, 1.48); near(g.best, 1.5); near(g.swing, 0.02); assert.equal(g.locked, true); near(g.staked, 100);
assert.equal(g.also.length, 1); near(g.also[0].pay, 102.98);
near(g.ev, 0.49 * 1.48 + 0.02 * 102.98 + 0.49 * 1.5);
const h = U[2];
near(h.swing, 36.54); assert.equal(h.locked, false); assert.equal(h.also.length, 0);
// a group with a single live result, or none at 5%+: swing 0, finite
const one = { name: "One", regions: [{ p: 1, pay: 3, label: "any" }] }, o1 = row("a", 1, -1, 0.5); one.rows = [o1]; o1.link = one;
near(unitsOf([o1], meta)[0].swing, 0);
const thin = { name: "Thin", regions: [{ p: 0.04, pay: 9, label: "x" }, { p: 0.03, pay: -2, label: "y" }] }, t1 = row("a", 1, -1, 0.5); thin.rows = [t1]; t1.link = thin;
assert.ok(Number.isFinite(unitsOf([t1], meta)[0].swing));

// Day: a section per settle day, soonest first, unknown last; rows by start; totals per section
U = unitsOf([a, b, c, d, e, f], meta);
let S = sections(U, "day");
assert.deepEqual(S.map((s) => s.key), ["2026-01-01", "2026-01-02", ""]);
assert.deepEqual(S[0].units.map((u) => u.rows[0].b.id), ["f", "c", "b"]);
assert.equal(S[0].n, 3); near(S[0].worst, -55); near(S[0].best, 50); near(S[0].staked, 55); near(S[0].ev, b.ev + c.ev + f.ev);
assert.deepEqual(S[1].units.map((u) => u.rows[0].b.id), ["e", "a"]);
assert.equal(S[2].units[0].rows[0].b.id, "d");
// Game: one section per game, bets across games under "*", sections by their first start, "*" and unknown last
S = sections(U, "game");
assert.deepEqual(S.map((s) => s.key), ["g2", "g1", "*", ""]);
assert.equal(S[0].n, 3); assert.equal(S[2].units[0].rows[0].b.id, "e");
// Swing: one list, biggest gap first
S = sections(U, "swing");
assert.equal(S.length, 1);
assert.deepEqual(S[0].units.map((u) => u.rows[0].b.id), ["e", "b", "c", "a", "d", "f"]);
assert.equal(S[0].n, 6);

// the swing bar: zero in the middle (50), the half-width is the biggest loss or win on the card
const Mx = scaleOf(U); near(Mx, 100);
let bar = barOf(U[0], Mx); near(bar.l, 45); near(bar.r, 60); near(bar.e, 50 + (a.ev / 100) * 50);
bar = barOf(U[5], Mx); near(bar.l, 50); near(bar.r, 57.5);            // the free bet starts at zero
near(scaleOf([]), 1);

// when a bet ends: its latest leg
assert.equal(lastStart({ legs: [{ commence: "2026-01-01T18:00:00Z" }, { gameId: "x" }] }, () => "2026-01-02T01:00:00Z"), "2026-01-02T01:00:00Z");
assert.equal(lastStart({ commence: "2026-01-03T00:00:00Z" }), "2026-01-03T00:00:00Z");
assert.equal(lastStart({}), "");
console.log("pjview ok");

// the spread of the total result (the Range tile's histogram): bars from worst to best with an edge at zero
{
  const { histOf, quantOf } = await import("../../site/js/pjview.js");
  const dist = [[-30, 0.1], [-10, 0.3], [0, 0.1], [5, 0.3], [20, 0.15], [60, 0.05]];
  const H = histOf(dist, -30, 60, 30);
  assert.equal(H.length, 30);
  near(H.reduce((s, b) => s + b.p, 0), 1);
  assert.ok(H.every((b) => b.x1 <= 1e-9 || b.x0 >= -1e-9), "no bar straddles zero");
  near(H[0].l, 0); near(H.at(-1).l + H.at(-1).w, 100);
  near(H.filter((b) => b.x1 <= 1e-9).reduce((s, b) => s + b.p, 0), 0.4);          // the losing side holds the losing chance
  near(Math.max(...H.map((b) => b.h)), 1);                                        // the tallest bar is full height
  near(H.at(-1).p, 0.05);                                                         // the best case lands in the last bar
  assert.equal(histOf(dist, 5, 5).length, 0);                                     // a locked result: nothing to draw
  assert.equal(histOf([], -1, 1).length, 0);
  assert.ok(histOf([[1, 0.5], [3, 0.5]], 1, 3, 10).every((b) => b.x0 >= 0));      // all gain: every bar on the gain side
  assert.ok(histOf([[-3, 0.5], [-1, 0.5]], -3, -1, 10).every((b) => b.x1 <= 0));
  // each bar knows what is inside it: how many distinct results, their real span, and the chance of ending there or lower
  assert.equal(H[0].n, 1); near(H[0].lo, -30); near(H[0].hi, -30); near(H[0].c, 0.1);
  near(H.at(-1).c, 1); assert.equal(H.at(-1).n, 1); near(H.at(-1).lo, 60);
  const empty = H.find((b) => b.p === 0); assert.equal(empty.n, 0); assert.equal(empty.lo, null);
  const wide = histOf([[1, 0.2], [2, 0.3], [9, 0.5]], 1, 9, 2);                    // two results share the first bar
  assert.equal(wide[0].n, 2); near(wide[0].lo, 1); near(wide[0].hi, 2); near(wide[0].c, 0.5); near(wide[1].c, 1);
  assert.ok(H.every((b, i) => i === 0 || b.c >= H[i - 1].c - 1e-12));
  near(quantOf(dist, 0.25), -10); near(quantOf(dist, 0.5), 0); near(quantOf(dist, 0.75), 5); near(quantOf(dist, 0.99), 60);
  assert.equal(quantOf([], 0.5), 0);
  console.log("pjview hist ok");
}

// By pick (Dec 25): every open leg once, with every bet it sits in. If it hits, those bets are worth what their other
// legs still make them; if it misses, a parlay is dead. Swing = the gap between the two.
{
  const leg = (player, side, point, gameId = "g1", market = "player_points") => ({ gameId, market, side, point, player, label: `${player} ${side} ${point}` });
  const L = { maxU: leg("Maxey", "Under", 25.5), sexU: leg("Sexton", "Under", 13.5), sexO: leg("Sexton", "Over", 13.5), gobO: leg("Gobert", "Over", 1.5, "g2", "player_assists"),
    alt: leg("Maxey", "Under", 25.5, "g1", "player_points_alternate") };
  const bet = (id, win, lose, legs) => { const p = legs.reduce((a, x) => a * (x.src === "final" && x.p === 0.5 ? 1 : x.p), 1);
    return { b: { id, label: `Bet ${id}` }, p, win, lose, ev: p * win + (1 - p) * lose, srcs: legs }; };
  const single = bet("s", 9, -10, [{ leg: L.maxU, p: 0.5, src: "board" }]);
  const parlay = bet("p", 40, -10, [{ leg: L.alt, p: 0.5, src: "board" }, { leg: L.sexU, p: 0.6, src: "board" }]);      // the alternate key is the same pick
  const three = bet("t", 90, -10, [{ leg: L.sexU, p: 0.6, src: "board" }, { leg: L.gobO, p: 1, src: "final" }, { leg: L.maxU, p: 0.5, src: "board" }]);
  const other = bet("o", 12, -10, [{ leg: L.sexO, p: 0.4, src: "board" }]);
  const dead = bet("d", 50, -10, [{ leg: L.gobO, p: 0, src: "final" }, { leg: L.sexU, p: 0.6, src: "board" }]);
  const noLeg = { b: { id: "n" }, p: 0.5, win: 5, lose: -5, ev: 0, srcs: [{ src: "when logged" }] };
  const pushed = { b: { id: "x" }, p: null, win: 0, lose: 0, ev: 0, push: true, srcs: [{ leg: L.maxU, p: 0.5, src: "final" }] };
  const starts = { g1: "2026-01-01T22:00:00Z", g2: "2026-01-02T01:00:00Z" };
  const P = picksOf([single, parlay, three, other, dead, noLeg, pushed], (id) => starts[id]);
  assert.deepEqual(P.map((x) => x.name), ["Maxey Under 25.5", "Sexton Under 13.5", "Sexton Over 13.5"]);      // biggest swing first; decided legs are not picks
  const mx = P[0];
  assert.equal(mx.n, 3); near(mx.p, 0.5); assert.equal(mx.start, starts.g1); assert.equal(mx.gameId, "g1");
  // hits: single wins 9; parlay then needs Sexton (0.6): 0.6*40 - 0.4*10 = 20; three-leg the same way: 0.6*90 - 0.4*10 = 50
  near(mx.best, 9 + 20 + 50); near(mx.worst, -30); near(mx.swing, 109);
  near(mx.ev, single.ev + parlay.ev + three.ev); near(mx.staked, 30); near(mx.top, 9 + 40 + 90);
  assert.deepEqual(mx.bets.map((x) => x.row.b.id), ["t", "p", "s"]);                                         // the bet that moves most on it first
  near(mx.bets[0].swing, 60); near(mx.bets[0].q, 0.6); near(mx.bets[2].q, 1);
  const sx = P[1];
  assert.equal(sx.n, 2); near(sx.best, (0.5 * 40 - 0.5 * 10) + (0.5 * 90 - 0.5 * 10)); near(sx.worst, -20);      // the dead parlay is not counted
  assert.equal(P[2].n, 1); near(P[2].swing, 22);                                                              // the other side of a number is its own pick
  assert.ok(P.every((x) => Number.isFinite(x.swing) && x.swing >= 0 && x.best >= x.worst));
  assert.deepEqual(picksOf([], () => ""), []);
  // the swing bar takes a pick like any other line
  const Mx = scaleOf(P), bb = barOf(mx, Mx); assert.ok(bb.l < 50 && bb.r > 50 && bb.e > bb.l && bb.e < bb.r);
  console.log("pjview picks ok");
}

// This game (Dec 25): every pick of the open bets that sits in one game, decided ones too, grouped by player (game
// lines first). A bet already lost on another leg has nothing riding and is counted apart.
{
  const leg = (player, side, point, market = "player_points", gameId = "g1", team) => ({ gameId, market, side, point, player, team, label: `${player || team || side} ${player || team ? side + " " : ""}${point ?? ""}`.trim() });
  const L = { aPts: leg("Alder", "Over", 9.5), aBlk: leg("Alder", "Under", 2.5, "player_blocks"), gri: leg("Birch", "Under", 2.5, "player_threes"),
    ml: { gameId: "g1", market: "h2h", side: "Home", label: "Home ML" }, tot: { gameId: "g1", market: "totals", side: "Over", point: 220.5, label: "Over 220.5" },
    rams: { gameId: "g2", market: "h2h", side: "Road", label: "Road ML" }, love: leg("Cedar", "Over", 224.5, "player_pass_yds", "g1") };
  const bet = (id, win, lose, legs) => { const p = legs.reduce((a, x) => a * (x.src === "final" && x.p === 0.5 ? 1 : x.p), 1);
    return { b: { id, label: `Bet ${id}` }, p, win, lose, ev: p * win + (1 - p) * lose, srcs: legs }; };
  const o = (l, p, src = "live") => ({ leg: l, p, src });
  const s1 = bet("s1", 24, -40, [o(L.aBlk, 0.6)]);                                         // a single
  const par = bet("par", 150, -10, [o(L.ml, 0.5), o(L.aPts, 0.4), o(L.rams, 0.5, "now")]);    // needs another game too
  const two = bet("two", 57, -20, [o(L.ml, 0.5), o(L.rams, 0.5, "now")]);
  const gs = bet("gs", 30, -45, [o(L.gri, 0.7)]), gp = bet("gp", 60, -10, [o(L.gri, 0.7), o(L.love, 1, "final")]);
  const dead = bet("dead", 80, -10, [o(L.tot, 0.55), o(L.rams, 0, "final")]);             // lost on the other game already
  const lostHere = bet("lh", 40, -10, [o(L.love, 1, "final"), o({ ...L.aPts, side: "Under", label: "Alder Under 9.5" }, 0, "final")]);
  const away = bet("away", 9, -10, [o(L.rams, 0.5, "now")]);
  const T = trackOf([s1, par, two, gs, gp, dead, lostHere, away, { b: { id: "n" }, p: 0.5, win: 1, lose: -1, ev: 0, srcs: [{ src: "when logged" }] }], "g1");
  assert.equal(T.nBets, 7); assert.equal(T.across, 3);                                     // bets with a pick here; of them, ones that need another game too
  assert.deepEqual(T.count, { open: 4, won: 1, lost: 1, push: 0, off: 1 });
  assert.deepEqual(T.groups.map((g) => g.name), ["Game result", "Birch", "Alder", "Cedar"]);      // game lines first, then most riding
  const game = T.groups[0], ml = game.picks[0];
  assert.deepEqual(game.picks.map((x) => x.name), ["Home ML", "Over 220.5"]);
  assert.equal(ml.state, "open"); assert.equal(ml.n, 2);
  // Home win: parlay then needs Alder 0.4 x Road 0.5 = 0.2 -> 0.2*150 - 0.8*10 = 22; two-leg needs Road 0.5 -> 0.5*57 - 0.5*20 = 18.5
  near(ml.best, 22 + 18.5); near(ml.worst, -30); near(ml.swing, 70.5); near(ml.staked, 30);
  assert.deepEqual(ml.bets.map((x) => x.row.b.id), ["two", "par"]);                          // 38.5 rides in the two-leg, 32 in the parlay
  assert.deepEqual(ml.bets[1].others.map((x) => [x.name, x.state, x.here]), [["Alder Over 9.5", "open", true], ["Road ML", "open", false]]);
  const tot = game.picks[1];
  assert.equal(tot.state, "off"); assert.equal(tot.n, 0); assert.equal(tot.deadN, 1); near(tot.swing, 0);      // its only bet is already lost
  const gr = T.groups[1].picks[0];
  assert.equal(gr.n, 2); near(gr.best, 30 + 60); near(gr.worst, -55); near(gr.swing, 145);   // the same pick at two apps is one line
  const ks = T.groups[2];
  assert.deepEqual(ks.picks.map((x) => [x.name, x.state]), [["Alder Under 2.5", "open"], ["Alder Over 9.5", "open"], ["Alder Under 9.5", "lost"]]);
  near(ks.picks[0].swing, 64); near(ks.picks[1].swing, 0.25 * 150 - 0.75 * 10 + 10);
  near(ks.picks[2].ev, -10); near(ks.picks[2].swing, 0); assert.equal(ks.picks[2].n, 1);    // a lost pick: its bets are gone
  const lv = T.groups[3].picks[0];
  assert.equal(lv.state, "won"); assert.equal(lv.n, 1); near(lv.ev, gp.ev); near(lv.swing, 0);      // already in: the bet lives on (the bet it shared with a lost leg does not count)
  assert.equal(lv.deadN, 1);
  near(T.swing, T.groups.flatMap((g) => g.picks).reduce((a, x) => Math.max(a, x.swing), 0));
  assert.ok(T.groups.every((g) => g.picks.every((x) => x.best >= x.worst - 1e-9)));
  // two bets on the same number (an arb or a middle: projected.js summary() links them) are one line under the player
  const hv = (side, point) => ({ gameId: "g1", market: "player_rush_yds", side, point, player: "Elm", label: `Elm ${side} ${point}` });
  const a1 = bet("a1", 51, -50.5, [o(hv("Over", 20.5), 0.5)]), a2 = bet("a2", 52, -49.5, [o(hv("Under", 21.5), 0.52)]);
  const link = { name: "Elm rush yds", rows: [a1, a2], regions: [{ label: "20 or fewer", p: 0.48, pay: 1.5 }, { label: "21", p: 0.02, pay: 103 }, { label: "22+", p: 0.5, pay: 1.47 }] };
  a1.link = link; a2.link = link;
  const TL = trackOf([a1, a2, s1], "g1");
  assert.equal(TL.nBets, 3); assert.deepEqual(TL.count, { open: 2, won: 0, lost: 0, push: 0, off: 0 });
  assert.deepEqual(TL.groups.map((g) => [g.name, g.picks.length]), [["Alder", 1], ["Elm", 1]]);      // the locked pair has almost nothing riding
  const hg = TL.groups[1].picks[0];
  assert.equal(hg.kind, "group"); assert.equal(hg.name, "Elm rush yds"); assert.equal(hg.rows.length, 2); assert.equal(hg.locked, true);
  near(hg.worst, 1.47); near(hg.best, 1.5); near(hg.swing, 0.03); assert.equal(hg.also.length, 1); assert.equal(hg.state, "open");
  assert.equal(hg.leg.player, "Elm"); assert.ok(hg.src && hg.key.startsWith("t|g|"));
  near(TL.swing, 64);
  const none = trackOf([away], "g1"); assert.equal(none.nBets, 0); assert.deepEqual(none.groups, []);
  console.log("pjview track ok");
}
