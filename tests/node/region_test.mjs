// Region switch (site/js/region.js): which books he can bet where he is, and what the site lists away from California.
import assert from "node:assert/strict";
import { REGIONS, regionOf, away, venueOk, edgesFor, oppsFor, regionState, offNote } from "../../site/js/region.js";

assert.equal(regionOf(null), "CA"); assert.equal(regionOf({}), "CA"); assert.equal(regionOf({ region: "nv" }), "NV"); assert.equal(regionOf({ region: "mars" }), "CA");
assert.equal(away("CA"), false); assert.equal(away("NV"), true);
assert.ok(venueOk("CA", "novig") && venueOk("NV", "betmgm") && !venueOk("NV", "novig") && !venueOk("NV", "prizepicks"));

const edges = [{ book: "novig", edge: 0.06 }, { book: "betmgm", edge: 0.03 }, { book: "prizepicks", pickem: true, edge: 0.05 }];
assert.equal(edgesFor("CA", edges), edges);                                 // at home nothing is touched
assert.deepEqual(edgesFor("NV", edges).map((e) => e.book), ["betmgm"]);
assert.deepEqual(edgesFor("NV", null), []);
const opps = [{ key: "a", legs: [{ book: "bovada" }, { book: "novig" }] }, { key: "b", legs: [{ book: "betmgm" }, { book: "novig" }] }, { key: "c", legs: [{ book: "betmgm" }, { book: "betmgm" }] }];
assert.equal(oppsFor("CA", opps), opps);
assert.deepEqual(oppsFor("NV", opps).map((o) => o.key), ["c"]);              // a pair needs both legs at a book he can use there

// what the header and Today say: the switch is his, the engine follows on its next run
let st = regionState({ region: "NV" }, { region: "CA" });
assert.deepEqual([st.want, st.running, st.pending, st.away], ["NV", "CA", true, true]);
assert.match(st.line, /Nevada/); assert.match(st.line, /next run/i);
st = regionState({ region: "NV" }, { region: "NV", regionVenues: ["BetMGM"] });
assert.deepEqual([st.pending, st.away], [false, true]); assert.match(st.line, /BetMGM only/); assert.match(st.line, /Nevada app/);
st = regionState({ region: "CA" }, { region: "NV" });
assert.deepEqual([st.want, st.pending, st.away], ["CA", true, false]); assert.match(st.line, /California/);
st = regionState({}, {});
assert.deepEqual([st.want, st.running, st.pending, st.away, st.line], ["CA", "CA", false, false, ""]);
st = regionState({ region: "NV" }, null);                                      // no status yet: still his choice
assert.equal(st.want, "NV");

// Bet tabs that only exist for the California exchanges
assert.equal(offNote("CA", "takes"), ""); assert.equal(offNote("NV", "edges"), "");
for (const t of ["opps", "takes", "makers", "live"]) assert.match(offNote("NV", t), /Nevada/);
assert.deepEqual(REGIONS.NV.venues, ["betmgm"]);
console.log("region ok");
