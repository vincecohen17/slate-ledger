// Edges > Teasers: NFL teaser legs priced off the sharp alternate-spread ladder (engine/teasers.py -> rep.teasers).
// The feed has no teaser prices, so this shows each leg's chance at its teased number and what each common price needs.
import { S } from "../store.js";
import { esc, prob, fmtTime } from "../util.js";

const sp = (x) => `${x > 0 ? "+" : ""}${x}`;
const PR = ["-110", "-120", "-130", "-135"];

function recordHtml() {
  const m = (S.reports?.methods?.methods || []).find((x) => x.key === "teaser_leg");
  const L = m?.live;
  if (!L?.n) return `<p class="tiny muted">No graded legs yet. Every leg at 73.9%+ inside a day of kickoff is paper-logged and graded from the final score.</p>`;
  return `<p class="tiny">Paper record: <b>${L.n}</b> legs over ${L.games ?? "?"} games, <b class="${(L.roi ?? 0) >= 0 ? "pos" : "neg"}">${((L.roi ?? 0) * 100).toFixed(1)}%</b> a leg at the -120 price${L.roiT != null ? ` (t ${L.roiT})` : ""}. Paper only.</p>`;
}

export function teasersHtml() {
  const T = S.reports?.teasers;
  if (!T) return `<p class="note">No teaser board yet: it fills on the next engine run with NFL alternate spreads.</p>`;
  const need = T.need || {};
  const clears = (p) => PR.filter((k) => p >= (need[k] ?? 1));
  const legRow = (x) => {
    const c = (k) => { const t = x.t?.[k]; return t ? `<td class="num" title="${t.exact ? "the sharp fair at this exact number" : "between the two nearest sharp numbers"}">${sp(t.pt)} · <b>${prob(t.p, 1)}</b>${t.exact ? "" : "<span class=\"muted\">~</span>"}</td>` : `<td class="muted">-</td>`; };
    const six = x.t?.["6.0"]; const ok = six ? clears(six.p) : [];
    return `<tr><td><b>${esc(x.team)}</b> ${sp(x.line)}${x.wong ? ` <span class="pill pos" title="six points cross both 3 and 7">crosses 3 and 7</span>` : ""}<div class="tiny muted">${esc(x.matchup)} · ${fmtTime(x.commence)}</div></td>${c("6.0")}${c("6.5")}${c("7.0")}<td>${ok.length ? `<span class="pill pos">worth a leg at ${ok[ok.length - 1]} or better</span>` : `<span class="tiny muted">under every price</span>`}</td></tr>`;
  };
  const pairRow = (p) => `<div class="card" style="margin:8px 0"><div><b>${p.legs.map((l) => `${esc(l.team)} ${sp(l.line)} → ${sp(l.pt)} (${prob(l.p, 1)})`).join(" + ")}</b></div>
    <div class="tiny" style="margin-top:4px">Both cover: <b>${prob(p.p, 1)}</b>. Worth taking at <b>${p.needDec.toFixed(2)}x</b> or better. ${PR.map((k) => `${k}: <b class="${p.ev[k] >= 0 ? "pos" : "neg"}">${(p.ev[k] * 100).toFixed(1)}%</b>`).join(" · ")}</div></div>`;
  const any = (T.legs || []).some((x) => x.t?.["6.0"] && clears(x.t["6.0"].p).length);
  return `<p class="note">A teaser moves each spread 6 points your way for one fixed price. It only pays when the move crosses the numbers NFL games land on, 3 and 7. Each leg's chance below is the sharp books' own price for that team at the teased number, so nothing here is our model. A two-team teaser needs each leg at ${PR.map((k) => `<b>${prob(need[k] ?? 0, 1)}</b> at ${k}`).join(", ")}. Check the price your book shows; the feed doesn't carry teaser prices.</p>
    ${recordHtml()}
    ${any ? "" : `<p class="note">Nothing on this week's board clears even -110 right now. That is the usual state: books shade the lines that tease well.</p>`}
    <div class="sec-title">Best two-team, 6-point pairs</div>${(T.pairs || []).map(pairRow).join("") || `<p class="tiny muted">No pairs: fewer than two games have a sharp alternate ladder yet.</p>`}
    <div class="sec-title">Every leg</div>
    <div class="tk-tbl"><table><thead><tr><th>Side</th><th>6 pts</th><th>6.5 pts</th><th>7 pts</th><th>Verdict at 6</th></tr></thead><tbody>${(T.legs || []).map(legRow).join("")}</tbody></table></div>
    <p class="tiny muted">Games more than four days out have no alternate ladder yet and aren't listed. ~ means the number sits between two sharp quotes.</p>`;
}
