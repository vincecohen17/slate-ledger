// node tests/node/today_test.mjs : the "proven" bar Today uses for edges (mirrors engine alerts.proven)
import assert from "node:assert/strict";
import { provenFor } from "../../site/js/proven.js";

const cell = (games, roi, roiT) => ({ games, roi, roiT });
const methods = [
  { key: "big_edge", name: "Price edge 5%+", status: "adopted", byKind: { line: cell(127, -0.005, -0.1), prop: cell(416, 0.174, 3.5) } },
  { key: "price_edge", name: "Price edge 3%+", status: "adopted", byKind: { line: cell(536, -0.06, -1.5), prop: cell(802, 0.074, 2.4) } },
  { key: "model_backs", name: "Model backs the edge", status: "adopted", byKind: { prop: cell(530, 0.076, 2.1), "pick'em": cell(185, -0.1, -1.2) } },
  { key: "steam_follow", name: "Steam", status: "promising", byKind: { prop: cell(509, 0.048, 2.5) } },
  { key: "pickem_stale", name: "Stale pick'em line", status: "testing", byKind: { "pick'em": cell(704, 0.019, 0.9) } },
];
const prop = { player: "A", edge: 0.06 }, line = { edge: 0.08 }, pick = { pickem: true, player: "A", edge: 0.15, support: 1.0 };
assert.equal(provenFor(prop, methods).name, "Price edge 5%+");                     // strongest record first
assert.equal(provenFor({ player: "A", edge: 0.035 }, methods).name, "Price edge 3%+");
assert.equal(provenFor({ player: "A", edge: 0.02 }, methods), null);              // under every rule's floor
assert.equal(provenFor(line, methods), null);                                      // game lines: losing record
assert.equal(provenFor(pick, methods), null);                                      // pick'em: no proven method
assert.equal(provenFor({ player: "A", edge: 0.02, fairMove: 0.03 }, methods), null); // steam is not adopted
assert.equal(provenFor(prop, []), null);
assert.equal(provenFor(prop, undefined), null);
assert.equal(provenFor(prop, Object.fromEntries(methods.map((m) => [m.key, m]))).name, "Price edge 5%+");   // object form
console.log("today tests passed");
