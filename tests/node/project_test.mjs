// projected.js project(): a bet no book prices and with no fair logged is still listed (at the chance its own price implies)
import assert from "node:assert/strict";
import { register } from "node:module";
// projected.js pulls the browser store and the Live view (Firebase over https): both are swapped for small stand-ins
const hooks = `export async function resolve(spec, ctx, next) {
  if (/(^|\\/)store\\.js$/.test(spec)) return { url: ${JSON.stringify(new URL("./stub_store.mjs", import.meta.url).href)}, shortCircuit: true };
  if (/views\\/live\\.js$/.test(spec)) return { url: "data:text/javascript,export const sitText = () => '';", shortCircuit: true };
  return next(spec, ctx);
}`;
register("data:text/javascript," + encodeURIComponent(hooks), import.meta.url);
const { project } = await import("../../site/js/projected.js");
const { srcWords } = await import("../../site/js/pjmath.js");

const leg = (o) => ({ gameId: "g-none", league: "EPL", market: "player_shots", side: "Over", point: 0.5, player: "Alder", team: "Home", label: "Alder Over 0.5 shots", fair: null, ...o });
// invented names and amounts: three legs nothing on the board prices, no fair logged
const unpriced = { id: "t1", status: "pending", stake: 10, dec: 2.6, am: 160, fairAtLog: null, legs: [leg({}), leg({ player: "Birch" }), leg({ player: "Cedar", market: "player_minutes" })] };
const r = project(unpriced, null);
assert.ok(r, "an unpriced bet is not dropped");
assert.equal(r.srcs[0].src, "no price");
assert.ok(Math.abs(r.p - 1 / 2.6) < 1e-9);
assert.ok(Math.abs(r.win - 16) < 1e-9 && Math.abs(r.lose + 10) < 1e-9);
assert.ok(Math.abs(r.ev) < 1e-9, "listed at its own price: expected 0");
assert.match(srcWords(r.srcs[0]), /no book prices this bet/);
// a fair logged on the bet still wins over the fallback
const logged = project({ ...unpriced, id: "t2", fairAtLog: 0.5 }, null);
assert.equal(logged.srcs[0].src, "when logged"); assert.equal(logged.p, 0.5);
// leg fairs logged: each leg "when logged", product of the three
const legFair = project({ ...unpriced, id: "t3", legs: unpriced.legs.map((l, i) => ({ ...l, fair: [0.99, 0.78, 0.74][i] })) }, null);
assert.ok(Math.abs(legFair.p - 0.99 * 0.78 * 0.74) < 1e-9); assert.equal(legFair.srcs.length, 3);
// nothing to price and no odds either: still left out
assert.equal(project({ id: "t4", status: "pending", stake: 10, legs: [] }, null), null);
console.log("project ok");
