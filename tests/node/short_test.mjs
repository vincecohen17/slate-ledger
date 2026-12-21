// the site's short-night ladder matches the engine's (build.py p_over_short); run: node tests/node/short_test.mjs
import { execFileSync } from "node:child_process";
import { pOver, pOverRow } from "../../site/js/dist.js";
const py = `
import sys, json; sys.path.insert(0, "engine")
import build as B
out = []
for sp in B.SHORT_K:
    for mk in B.SHORT_K[sp]:
        for ms in (1.4, 6.2, 25.8):
            for pt in (0.5, 3, 7.5, 20, 31.5):
                out.append([sp, mk, ms, pt, B.p_over_short(mk, ms, pt, sp)])
print(json.dumps(out))`;
let bad = 0, n = 0;
for (const [sp, mk, meanS, pt, p] of JSON.parse(execFileSync("python3", ["-c", py], { cwd: new URL("../..", import.meta.url).pathname }))) {
  n++; if (Math.abs(pOverRow(mk, { mean: 1, meanS }, pt, sp) - p) > 1e-6) { bad++; console.log("differs", sp, mk, meanS, pt, p); }
}
if (pOverRow("player_points", { mean: 20 }, 24.5, "basketball_nba") !== pOver("player_points", 20, 24.5, "basketball_nba")) bad++;   // no meanS: the plain shape
if (pOverRow("player_points", { mean: 20, meanS: 21 }, 24.5, "basketball_wnba") !== pOver("player_points", 20, 24.5, "basketball_wnba")) bad++;
console.log(bad ? `${bad} FAILED` : `short nights: ${n} ladder points match the engine`);
process.exit(bad ? 1 : 0);
