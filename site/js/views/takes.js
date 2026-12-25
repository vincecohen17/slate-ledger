// Edges > Take orders (Dec 14, Vince: "spot the most +EV bets on sites where humans make the orders"): resting orders on
// the peer-to-peer exchanges (Novig, ProphetX, Kalshi, Polymarket US) that beat the sharp no-vig fair right now, ranked by
// what they're worth at the size actually on offer. Built from the board's edges (S.edges), so it needs no extra pulls;
// Polymarket's size comes from its own order book for the top ones (engine/polydepth.py).
import { S, loadProps, propsFor } from "../store.js";
import { esc, bookLogo, money, kUsd, $$, odds, oddsP, ago } from "../util.js";
import { edgeCard, fold } from "./common.js";
import { findLine, findProp } from "../projected.js";
import { takeView, PRICES, costOf, evOf, worth } from "../takeview.js";

const EXCH = { novig: "Novig", prophetx: "ProphetX", kalshi: "Kalshi", polymarket_us: "Polymarket US" };
// Filters (Dec 25, Vince: "sort primarily by edge % and add filters for price so I can find reasonable 5% edges easily"):
// the list opens on 5%+ edges at -400 to +400, biggest edge first; the math is in takeview.js. Kept for the session.
const TF = { venue: "All", league: "All", min: 0.05, sort: "edge", kind: "All", price: "mid", hideLosing: false };
try { Object.assign(TF, JSON.parse(sessionStorage.getItem("sl.take") || "{}")); } catch { /* no storage: defaults */ }
const keep = () => { try { sessionStorage.setItem("sl.take", JSON.stringify(TF)); } catch { /* fine */ } };
const cost = costOf;
const SORTS = [["edge", "Edge %"], ["ev", "EV %"], ["dollars", "$ expected"]];

export function takeItems() {
  const now = Date.now() + 2 * 60000;
  return (S.edges || []).filter((e) => EXCH[e.book] && !e.pickem && !e.model && !e.est && !e.live &&
    (e.fairWeight ?? 0) >= 2 &&                   // a fair the sharp / multi-book market sets, not our model
    e.edge >= 0.005 && e.edge < 0.25 && cost(e) > 0.03 && cost(e) < 0.97 &&  // past 25 pts is a feed error, not an order
    new Date(e.commence) > now);
}

export function takesHtml() {
  const all = takeItems();
  const leagues = ["All", ...new Set(all.map((e) => e.league))];
  if (!leagues.includes(TF.league)) TF.league = "All";
  const { items, hidden } = takeView(all, TF);
  const sel = (key, opts, name) => `<label class="ed-sel"><span>${name}</span><select data-tk="${key}">${opts.map(([v, l]) => `<option value="${esc(String(v))}" ${String(TF[key]) === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
  const sized = items.filter((e) => e.avail != null), tot = sized.reduce((s, e) => s + worth(e), 0);
  const head = (e) => {
    const w = worth(e);
    return `<div class="row tiny" style="justify-content:space-between;gap:6px;margin:0 2px 4px">
      <span><b class="pos">+${(e.edge * 100).toFixed(1)} pts edge</b> · +${(evOf(e) * 100).toFixed(1)}% EV</span>
      <span class="muted">${e.avail != null ? `${kUsd(e.avail)} on offer · ≈ <b class="${w > 0 ? "pos" : ""}">${money(w)}</b> expected${e.avail > 1000 ? " on $1k" : ""}` : `size unknown: check the app`}</span></div>
      ${e.muted ? `<div class="tiny warn" style="margin:0 2px 4px">Our record: ${esc(e.muted)}${e.policy ? " (off by rule)" : " (this kind has lost to its fair)"}</div>` : ""}
      <details class="tk-math" data-tkm="${esc(keyOf(e))}"><summary class="tiny">Show the math</summary><div class="tk-mb tiny muted">Loading every book's price…</div></details>`;
  };
  return `    <div class="ed-filters six">${sel("sort", SORTS, "Sort")}${sel("min", [0.02, 0.03, 0.05, 0.08].map((m) => [m, `${m * 100}%+ edge`]), "Edge")}${sel("price", PRICES.map((p) => [p.key, p.label]), "Price")}${sel("venue", [["All", "All venues"], ...Object.entries(EXCH)], "Venue")}${sel("league", leagues.map((l) => [l, l]), "League")}${sel("kind", [["All", "All types"], ["Lines", "Game lines"], ["Props", "Props"]], "Type")}</div>
    <div class="bar" style="margin-top:0"><button class="chip ${TF.hideLosing ? "on" : ""}" data-tkhide="1">Hide kinds our record says lose</button></div>
    <div class="tiny muted" style="margin:4px 2px 10px">${items.length} open${hidden ? ` · ${hidden} more outside these filters` : ""}${sized.length ? ` · ${sized.length} with a known size, worth ≈ ${money(tot)} if you took them all` : ""}</div>
    ${items.length ? `<div class="grid tight">${items.slice(0, 120).map((e) => `<div>${head(e)}${edgeCard(e)}</div>`).join("")}</div>`
      : `<div class="empty"><h3>Nothing at this edge and price right now</h3>${hidden ? `${hidden} order${hidden > 1 ? "s" : ""} sit outside these filters: lower the edge or widen the price. ` : ""}Orders that beat the sharp number get taken fast, usually within minutes of a line move.</div>`}
    ${fold("take-how", "How taking these has done, and how this tab works", `${recordHtml()}<p class="note" style="margin:10px 0 0">Resting orders on the person-to-person exchanges, where other bettors set the prices, that beat the sharp no-vig fair right now. Take one and you're buying from someone who priced it wrong. Edge is the fair chance minus the all-in price, in points; EV is that edge as a return on each $1; expected $ counts the size on offer (capped at $1k). The price filter works on the all-in price. The fair comes from the sharp books and the market consensus, not our model. Prices include fees, and Polymarket's size comes from its order book for the top ones. Each card's Log button records the take at that price.</p>`)}`;
}

// ---- "Show the math" (Dec 14, Vince): every book's price on this exact bet, its own no-vig split, the weight it carries in
// our fair, the weighted average, any record-based shift, then the venue's all-in cost against that fair -> edge and EV.
// Quotes carry w / nv / vig / wx from build._finish_line; rows built before that ship fall back to plain prices.
const keyOf = (e) => [e.gameId, e.market, e.side, e.point ?? "", e.player || "", e.book].join("|");
const BYKEY = new Map();
const N = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]/g, "");
const KIND = { sharp: "sharp book", exchange: "exchange", book: "sportsbook", dfs: "pick'em", other: "other" };

function rowFor(e) {
  if (e.player) return findProp(propsFor(e.gameId), e);
  const g = S.games.get(e.gameId);
  return g ? findLine(g.lines, g.home, e) : null;
}
function mathHtml(e, r) {
  const side = r.outcomes.find((o) => N(o) === N(e.side)) || e.side;
  const other = r.outcomes.find((o) => o !== side);
  const qs = (r.quotes || []).filter((q) => q.kind !== "dfs");
  const used = qs.filter((q) => q.w > 0 && q.nv), hasW = qs.some((q) => q.w != null);
  const W = used.reduce((s, q) => s + q.w, 0);
  const avg = W ? used.reduce((s, q) => s + q.w * q.nv[side], 0) / W : null;
  const px = (q, o) => q.prices?.[o] ? odds(q.prices[o].allInAm ?? q.prices[o].am) : `<span class="muted">–</span>`;
  const rows = qs.map((q) => `<tr class="${q.book === e.book ? "tk-me" : ""}${q.w === 0 ? " tk-out" : ""}">
      <td>${bookLogo(q.book, q.name, 14)} ${esc(q.name)}<div class="muted">${KIND[q.kind] || q.kind}${q.stale ? " · stale" : ""}${q.updated ? ` · ${ago(q.updated)}` : ""}</div></td>
      <td class="r">${px(q, side)}</td><td class="r">${px(q, other)}</td>
      <td class="r">${q.vig != null ? `${(q.vig * 100).toFixed(1)}%` : "–"}</td>
      <td class="r">${q.nv ? `${(q.nv[side] * 100).toFixed(1)}%` : "–"}</td>
      <td class="r">${q.w > 0 ? `<b>${(+q.w).toFixed(2)}</b>${W ? `<div class="muted">${Math.round(q.w / W * 100)}%</div>` : ""}` : q.w === 0 ? `<span class="muted">${esc(q.wx || "left out")}</span>` : "–"}</td></tr>`).join("");
  const raw = r.fairRaw?.[side], fair = r.fair?.[side];
  const c = cost(e), ev = fair / c - 1;
  const steps = [];
  if (avg != null) steps.push(`Weighted average of the ${used.length} two-sided quote${used.length > 1 ? "s" : ""} in the fair (weight ${W.toFixed(2)}${r.fairSource === "all books" ? ", no sharp book here so every book counts once" : ""}): <b>${(avg * 100).toFixed(1)}%</b> for ${esc(side)}`);
  if (r.fairShift && raw != null) steps.push(`Our record's correction for this market (${r.fairShift > 0 ? "+" : ""}${r.fairShift.toFixed(3)} on the log-odds scale): ${(raw * 100).toFixed(1)}% → <b>${(fair * 100).toFixed(1)}%</b>`);
  steps.push(`Fair: <b>${oddsP(fair)}</b>`);
  steps.push(`${esc(e.bookName || e.book)} sells it at ${odds(e.am)}, <b>${(c * 100).toFixed(1)}¢</b> all-in${["kalshi", "polymarket_us"].includes(e.book) ? " with the fee" : ""}`);
  steps.push(`Edge: ${(fair * 100).toFixed(1)}% − ${(c * 100).toFixed(1)}% = <b>${((fair - c) * 100).toFixed(1)} pts</b> · EV = ${(fair * 100).toFixed(1)} ÷ ${(c * 100).toFixed(1)} − 1 = <b class="${ev > 0 ? "pos" : "neg"}">${ev > 0 ? "+" : ""}${(ev * 100).toFixed(1)}%</b> per $1`);
  if (e.avail != null) steps.push(`On offer: ${kUsd(e.avail)}${e.availSrc === "book" ? " (read from its order book)" : ""} → ≈ ${money(ev * Math.min(e.avail, 1000))} expected if you take it all${e.avail > 1000 ? " (counted on $1k)" : ""}`);
  return `<div class="tk-tbl"><table><thead><tr><th>Book</th><th class="r">${esc(side)}</th><th class="r">${esc(other || "Other side")}</th><th class="r">Vig</th><th class="r">No-vig ${esc(side)}</th><th class="r">Weight</th></tr></thead><tbody>${rows}</tbody></table></div>
    ${hasW ? "" : `<div class="muted">This row was built before the per-book weights shipped; the next pull adds them.</div>`}
    <ol class="tk-steps">${steps.map((x) => `<li>${x}</li>`).join("")}</ol>
    <div class="muted">Each book's no-vig split is its two prices scaled to add to 100%. Sharper books count more (Pinnacle 4, Circa and Betfair 3, Matchbook 2.5, Novig and ProphetX 2, Kalshi, Polymarket, LowVig and BetOnline 1.5, soft books 0.25 to 0.75); one-sided, crossed or very wide quotes are shown but left out.</div>`;
}
function fillMath(d) {
  const e = BYKEY.get(d.dataset.tkm), body = d.querySelector(".tk-mb");
  if (!e || !body) return;
  loadProps(e.gameId);   // this game's main prop rows plus its alternate lines and rows
  let n = 0;
  const tick = () => {
    const r = rowFor(e);
    if (r && r.quotes) { body.className = "tk-mb tiny"; body.innerHTML = mathHtml(e, r); return; }
    if (++n > 40) { body.textContent = "Couldn't find this line's book prices on the board right now; it may have just moved."; return; }
    setTimeout(tick, 250);
  };
  tick();
}

// ---- the tab's own record (Dec 15, Vince: "tracking on how the take screen does"): engine/methods.py "take" (every exchange
// price 2%+ past the sharp fair the edge card logged, one side per bet, graded on results) and "take_kept" (only the ones our
// rules left on, from Dec 15), by venue, edge size and lines vs props; ROI flat at the flagged price, t clustered by game.
const VN = { novig: "Novig", prophetx: "ProphetX", kalshi: "Kalshi", polymarket_us: "Polymarket US" };
const sg = (v) => (v == null ? "–" : `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)}%`);
const cell = (s) => !s || !s.n ? `<td class="r muted">–</td><td class="r muted">–</td><td class="r muted">–</td>`
  : `<td class="r">${s.games ?? "–"}</td><td class="r ${s.roi > 0 ? "pos" : "neg"}">${sg(s.roi)}${s.roiSE ? `<span class="muted"> ±${(s.roiSE * 100).toFixed(1)}</span>` : ""}</td><td class="r ${s.roiT >= 2 ? "pos" : s.roiT <= -2 ? "neg" : ""}">${s.roiT ?? "–"}</td>`;
function recordHtml() {
  const M = S.reports?.methods?.methods || [];
  const all = M.find((m) => m.key === "take"), kept = M.find((m) => m.key === "take_kept");
  if (!all?.live?.n) return `<div class="card tiny muted">The tab's record builds on the next engine run: every exchange price 2%+ past the sharp fair we've logged, graded on results.</div>`;
  const L = all.live, rows = [];
  rows.push(`<tr><td><b>Everything this tab would show</b></td>${cell(L)}</tr>`);
  if (kept?.live?.n) rows.push(`<tr><td>Only what our rules keep (since Dec 15)</td>${cell(kept.live)}</tr>`);
  if (L.recent) rows.push(`<tr><td>Last 14 days</td><td class="r">${L.recent.games}</td><td class="r ${L.recent.roi > 0 ? "pos" : "neg"}">${sg(L.recent.roi)}</td><td class="r muted">–</td></tr>`);
  const grp = (title, obj, name) => obj ? `<tr class="tk-grp"><td colspan="4">${title}</td></tr>` + Object.entries(obj).map(([k, s]) => `<tr><td>${esc(name ? name[k] || k : k)}</td>${cell(s)}</tr>`).join("") : "";
  return `<div class="card tk-rec"><div class="row" style="justify-content:space-between;gap:8px;flex-wrap:wrap"><b>How taking these has done</b><span class="tiny muted">Methods board status: ${esc(all.status)}</span></div>
    <div class="tiny muted">Flat $1 at the flagged price, one side per bet (its best exchange), graded on results. ± is one standard error and t is clustered by game: past ±2 is real, inside it could be luck.</div>
    <div class="tk-tbl"><table><thead><tr><th></th><th class="r">Games</th><th class="r">ROI</th><th class="r">t</th></tr></thead><tbody>${rows.join("")}
    ${grp("By venue", all.byVenue, VN)}${grp("By edge size", all.bySize)}${grp("Lines vs props", all.byKind, { line: "Game lines", prop: "Player props" })}</tbody></table></div></div>`;
}

export function bindTakes(el, rerender) {
  BYKEY.clear(); takeItems().forEach((e) => BYKEY.set(keyOf(e), e));
  $$("details.tk-math", el).forEach((d) => d.addEventListener("toggle", () => { if (d.open) fillMath(d); }));
  $$("select[data-tk]", el).forEach((x) => x.onchange = () => { const k = x.dataset.tk; TF[k] = k === "min" ? +x.value : x.value; keep(); rerender(); });
  $$("[data-tkhide]", el).forEach((b) => b.onclick = () => { TF.hideLosing = !TF.hideLosing; keep(); rerender(); });
}
