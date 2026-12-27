// Bet > Live takes (Dec 27, Vince: "a window that'll show bets like this so I can find them and bet them using the link"): one compact
// row for every exchange price that beats the sharp fair right now, thin and off-by-rule ones included, biggest edge first. The rows
// are the board's edges with the fast read laid over them (store.js applyFast: prices, sizes and, where a pass read it, the book's
// next prices in e.lv), so the page updates itself as each pass lands. The math is in takelive.js.
import { S } from "../store.js";
import { esc, bookLogo, money, odds, prob, fmtTime, amFromProb, oddsTxtP, TZ, $$ } from "../util.js";
import { openBtn } from "./common.js";
import { fastKey } from "../fast.js";
import { liveRows, EXCH, isNew } from "../takelive.js";

const LF = { minEv: 0.05, sort: "edge", venue: "All", league: "All", sized: false };
try { Object.assign(LF, JSON.parse(sessionStorage.getItem("sl.livetakes") || "{}")); } catch { /* no storage: defaults */ }
const keep = () => { try { sessionStorage.setItem("sl.livetakes", JSON.stringify(LF)); } catch { /* fine */ } };
const SEEN = {}, OPEN = new Set();
let first = true, tick = null;
const EVS = [0.02, 0.03, 0.05, 0.08, 0.1, 0.15, 0.2];
const SORTS = [["edge", "Edge pts"], ["ev", "EV %"], ["exp", "$ expected"]];
const usd = (v) => (v >= 100 ? `$${Math.round(v)}` : `$${v.toFixed(2)}`);
const pc = (x, d = 1) => `${(x * 100).toFixed(d)}%`;
// "Thunder @ Rockets" and "Today 12:40 PM": a row has one line for where and when
const shortMu = (m) => String(m || "").split(" @ ").map((t) => t.trim().split(" ").pop()).join(" @ ");
const dayKey = (t) => new Date(t).toLocaleDateString("en-CA", { timeZone: TZ });
const shortWhen = (iso, now) => (dayKey(iso) === dayKey(now) ? "Today" : dayKey(iso) === dayKey(now + 86400000) ? "Tomorrow"
  : new Date(iso).toLocaleDateString("en-US", { timeZone: TZ, weekday: "short" })) + " " + fmtTime(iso);

export const liveCount = () => liveRows(S.edges, { ...LF, venue: "All", league: "All", sized: false }).rows.length;

// "12s ago": how old the exchanges' own read is; the board's own time when no fast read is in use
const ageTxt = (iso) => { const s = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000)); return s < 90 ? `${s}s ago` : `${Math.round(s / 60)} min ago`; };
const freshHtml = () => S.fastAt
  ? `Exchange prices read <b data-ltage="${esc(S.fastAt)}">${ageTxt(S.fastAt)}</b>`
  : `<span class="warn">No live read right now</span>: prices are the last full run's${S.status?.updated ? ` (<span data-ltage="${esc(S.status.updated)}">${ageTxt(S.status.updated)}</span>)` : ""}`;

function sizeLine(r) {
  if (!r.sized) return r.avail === 0 ? `<span class="muted">Under $1 at this price</span>`
    : `<span class="muted">Size not read yet: check the app</span>`;
  const f = r.fill;
  return `Bet <b>${usd(f.stake)}</b> at ${pc(LF.minEv, 0)}+ EV · ≈ <b class="pos">${money(f.exp)}</b>${f.levels > 1 ? ` <span class="muted">(${f.levels} prices deep)</span>` : ""}`;
}

function bookHtml(r) {
  if (!r.sized) return `<div class="tiny muted">The book behind this price has not been read.</div>`;
  let cum = 0;
  return `<table class="tbl tiny lt-book"><thead><tr><th>Price</th><th class="r">On offer</th><th class="r">EV there</th><th class="r">Running total</th></tr></thead><tbody>${
    r.levels.map(([c, d]) => { cum += d; const ev = r.fair / c - 1; return `<tr class="${ev < LF.minEv - 1e-9 ? "muted" : ""}"><td>${esc(oddsTxtP(c))}</td><td class="r">${usd(d)}</td><td class="r ${ev > 0 ? "pos" : "neg"}">${ev > 0 ? "+" : ""}${pc(ev)}</td><td class="r">${usd(cum)}</td></tr>`; }).join("")
  }</tbody></table><div class="tiny muted">${r.fill.stake ? `${usd(r.fill.stake)} sits at ${pc(LF.minEv, 0)}+ EV, down to ${esc(oddsTxtP(r.fill.worst))}; blended ${esc(oddsTxtP(r.fill.cost))}, +${pc(r.fill.ev)} EV. ` : ""}Prices are all-in (the app's fee included). Greyed rows are under your ${pc(LF.minEv, 0)} EV bar.</div>`;
}

function rowHtml(r, now) {
  const k = fastKey(r), fresh = isNew(SEEN, k, now), stake = r.fill.stake > 0 ? +r.fill.stake.toFixed(2) : 0;
  const log = { label: r.label, gameId: r.gameId, league: r.league, matchup: r.matchup, commence: r.commence, market: r.market, side: r.side, point: r.point,
    player: r.player || null, team: r.team || null, am: r.am ?? amFromProb(r.cost), venue: r.book, venueName: r.bookName || EXCH[r.book], fair: r.fair, source: "take",
    ...(stake ? { stake } : {}) };
  return `<div class="lt-row${fresh ? " new" : ""}">
    <div class="lt-what">
      <div class="lt-lab"><b>${esc(r.label || `${r.player || r.team || ""} ${r.side} ${r.point ?? ""}`)}</b>${fresh ? ` <span class="pill pos">new</span>` : ""}</div>
      <div class="tiny muted lt-sub"><span class="lt-v">${bookLogo(r.book, EXCH[r.book], 13)}${esc(EXCH[r.book])}</span> · ${esc(shortMu(r.matchup))} · ${esc(shortWhen(r.commence, now))}</div>
      <div class="lt-nums"><span>${odds(r.am ?? amFromProb(r.cost))}</span><span class="tiny muted">fair ${prob(r.fair, 1)}</span><b class="pos">+${(r.edge * 100).toFixed(1)} pts · +${pc(r.ev)} EV</b></div>
      <div class="tiny lt-size">${sizeLine(r)}</div>
      ${r.muted ? `<div class="tiny warn">${r.policy ? "Off by rule" : "Has lost to its fair"}: ${esc(r.muted)}</div>` : ""}
    </div>
    <div class="lt-act">${openBtn(r, stake)}<button class="btn sm ghost" data-log='${esc(JSON.stringify(log))}'>Log</button></div>
    <details class="lt-more" data-ltk="${esc(k)}"${OPEN.has(k) ? " open" : ""}><summary class="tiny">${r.sized ? `Book: ${r.levels.length} price${r.levels.length > 1 ? "s" : ""}` : "Book"}</summary>${bookHtml(r)}</details>
  </div>`;
}

export function liveTakesHtml() {
  const now = Date.now();
  const base = liveRows(S.edges, { ...LF, venue: "All", league: "All", sized: false, minEv: 0 }, now).rows;
  const leagues = ["All", ...new Set(base.map((e) => e.league))];
  if (!leagues.includes(LF.league)) LF.league = "All";
  const { rows, total, hidden } = liveRows(S.edges, LF, now);
  for (const r of rows) { const k = fastKey(r); if (SEEN[k] == null) SEEN[k] = first ? 0 : now; }      // what was there when the page opened is not "new"
  if (rows.length || S.status) first = first && !rows.length && !(S.edges || []).length;              // the baseline is the first board that has loaded
  const sel = (key, opts, name) => `<label class="ed-sel"><span>${name}</span><select data-lt="${key}">${opts.map(([v, l]) => `<option value="${esc(String(v))}" ${String(LF[key]) === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
  const sized = rows.filter((r) => r.sized), tot = sized.reduce((s, r) => s + r.fill.exp, 0), stake = sized.reduce((s, r) => s + r.fill.stake, 0);
  return `<div class="lt-head tiny">${freshHtml()} · updates by itself</div>
    <div class="ed-filters">${sel("minEv", EVS.map((m) => [m, `${m * 100}%+ EV`]), "Bet down to")}${sel("sort", SORTS, "Sort")}${sel("venue", [["All", "All venues"], ...Object.entries(EXCH)], "Venue")}${sel("league", leagues.map((l) => [l, l === "All" ? "All leagues" : l]), "League")}<label class="ed-sel"><span>Size</span><select data-lt="sized"><option value="" ${LF.sized ? "" : "selected"}>Any, thin too</option><option value="1" ${LF.sized ? "selected" : ""}>Money read</option></select></label></div>
    <div class="tiny muted" style="margin:0 2px 8px">${rows.length} at ${pc(LF.minEv, 0)}+ EV${hidden ? ` · ${hidden} more under it or filtered out` : ""}${sized.length ? ` · ${sized.length} with the book read: ${usd(stake)} to bet, ≈ ${money(tot)} expected` : ""}</div>
    ${rows.length ? `<div class="lt-list">${rows.slice(0, 150).map((r) => rowHtml(r, now)).join("")}</div>`
      : `<div class="empty"><h3>Nothing at ${pc(LF.minEv, 0)}+ EV right now</h3>${total ? `${total} exchange price${total > 1 ? "s" : ""} beat the fair by less: lower "Bet down to". ` : ""}This page fills as exchange prices fall behind the sharp books.</div>`}
    <p class="note tiny" style="margin:12px 2px 0">Every price here is an order someone left on Novig, ProphetX, Kalshi or Polymarket that costs less than the sharp books' no-vig fair. "Bet $X" is what the book holds with every dollar still at your EV bar or better; thin ones are listed too, since a small good price is still a good price. The slip link opens the app; you confirm the bet there, then tap Log.</p>`;
}

export function bindLiveTakes(el, rerender) {
  $$("[data-lt]", el).forEach((s) => s.onchange = () => {
    const k = s.dataset.lt;
    LF[k] = k === "minEv" ? +s.value : k === "sized" ? !!s.value : s.value;
    keep(); rerender();
  });
  $$("details[data-ltk]", el).forEach((d) => d.ontoggle = () => { if (d.open) OPEN.add(d.dataset.ltk); else OPEN.delete(d.dataset.ltk); });
  clearInterval(tick);          // the read's age counts up between passes
  tick = setInterval(() => {
    const ns = $$("[data-ltage]");
    if (!ns.length) { clearInterval(tick); return; }
    ns.forEach((n) => { n.textContent = ageTxt(n.dataset.ltage); });
  }, 1000);
}
