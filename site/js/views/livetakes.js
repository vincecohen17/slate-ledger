// Bet > Live takes (Dec 27, Vince: "a window that'll show bets like this so I can find them and bet them using the link"): one compact
// row for every exchange price that beats the sharp fair right now with real money behind it, on games starting soon, biggest edge
// first (later the same day, Vince: most rows were a cent of Polymarket volume, and the night before's big edges are gone by game
// time: so the default is $10+ at the EV bar and a start within 3 hours; both are filters, and the cut rows are counted). The rows
// are the board's edges with the fast read laid over them (store.js applyFast: prices, sizes and, where a pass read it, the book's
// next prices in e.lv), so the page updates itself as each pass lands. The math is in takelive.js.
import { S } from "../store.js";
import { esc, bookLogo, money, odds, prob, fmtTime, amFromProb, oddsTxtP, TZ, $$ } from "../util.js";
import { openBtn } from "./common.js";
import { fastKey } from "../fast.js";
import { liveRows, EXCH, isNew, MIN_SIZE, WITHIN_H } from "../takelive.js";

const LF = { minEv: 0.05, sort: "edge", venue: "All", league: "All", minSize: MIN_SIZE, within: WITHIN_H };
try { Object.assign(LF, JSON.parse(sessionStorage.getItem("sl.livetakes2") || "{}")); } catch { /* no storage: defaults */ }
const keep = () => { try { sessionStorage.setItem("sl.livetakes2", JSON.stringify(LF)); } catch { /* fine */ } };
const SEEN = {}, OPEN = new Set();
let first = true, tick = null;
const EVS = [0.02, 0.03, 0.05, 0.08, 0.1, 0.15, 0.2];
const SORTS = [["edge", "Edge pts"], ["ev", "EV %"], ["exp", "$ expected"], ["soon", "Starts soonest"]];
const SIZES = [[0, "Any, unread too"], [5, "$5+"], [10, "$10+"], [25, "$25+"], [50, "$50+"], [100, "$100+"]];
const WITHINS = [[1, "Within 1 h"], [3, "Within 3 h"], [6, "Within 6 h"], [12, "Within 12 h"], [24, "Within 24 h"], [0, "Any start"]];
// "in 42 min", "in 2 h 10": how long until the game starts
const inTxt = (ms) => { const m = Math.max(0, Math.round(ms / 60000)); return m < 60 ? `in ${m} min` : `in ${Math.floor(m / 60)} h${m % 60 ? " " + (m % 60) : ""}`; };
const usd = (v) => (v >= 100 ? `$${Math.round(v)}` : `$${v.toFixed(2)}`);
const pc = (x, d = 1) => `${(x * 100).toFixed(d)}%`;
// "Thunder @ Rockets" and "Today 12:40 PM": a row has one line for where and when
const shortMu = (m) => String(m || "").split(" @ ").map((t) => t.trim().split(" ").pop()).join(" @ ");
const dayKey = (t) => new Date(t).toLocaleDateString("en-CA", { timeZone: TZ });
const shortWhen = (iso, now) => (dayKey(iso) === dayKey(now) ? "Today" : dayKey(iso) === dayKey(now + 86400000) ? "Tomorrow"
  : new Date(iso).toLocaleDateString("en-US", { timeZone: TZ, weekday: "short" })) + " " + fmtTime(iso);

export const liveCount = () => liveRows(S.edges, { ...LF, venue: "All", league: "All" }).rows.length;

// "12s ago": how old the exchanges' own read is; the board's own time when no fast read is in use
const ageTxt = (iso) => { const s = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000)); return s < 90 ? `${s}s ago` : `${Math.round(s / 60)} min ago`; };
const freshHtml = () => S.fastAt
  ? `Exchange prices read <b data-ltage="${esc(S.fastAt)}">${ageTxt(S.fastAt)}</b>`
  : `<span class="warn">No live read right now</span>: prices are the last full run's${S.status?.updated ? ` (<span data-ltage="${esc(S.status.updated)}">${ageTxt(S.status.updated)}</span>)` : ""}`;

function sizeLine(r) {
  if (!r.sized) return `<span class="muted">Size not read yet: check the app</span>`;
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
  const am = r.fill.levels > 1 || r.am == null ? amFromProb(r.cost) : r.am;      // several prices deep: the price the whole stake gets
  const log = { label: r.label, gameId: r.gameId, league: r.league, matchup: r.matchup, commence: r.commence, market: r.market, side: r.side, point: r.point,
    player: r.player || null, team: r.team || null, am, venue: r.book, venueName: r.bookName || EXCH[r.book], fair: r.fair, source: "take",
    ...(stake ? { stake } : {}) };
  return `<div class="lt-row${fresh ? " new" : ""}">
    <div class="lt-what">
      <div class="lt-lab"><b>${esc(r.label || `${r.player || r.team || ""} ${r.side} ${r.point ?? ""}`)}</b>${fresh ? ` <span class="pill pos">new</span>` : ""}</div>
      <div class="tiny muted lt-sub"><span class="lt-v">${bookLogo(r.book, EXCH[r.book], 13)}${esc(EXCH[r.book])}</span> · ${esc(shortMu(r.matchup))} · ${esc(shortWhen(r.commence, now))} · <b>${inTxt(r.startsIn)}</b></div>
      <div class="lt-nums"><span>${odds(am)}</span><span class="tiny muted">fair ${prob(r.fair, 1)}</span><b class="pos">+${(r.edge * 100).toFixed(1)} pts · +${pc(r.ev)} EV</b></div>
      <div class="tiny lt-size">${sizeLine(r)}</div>
      ${r.muted ? `<div class="tiny warn">${r.policy ? "Off by rule" : "Has lost to its fair"}: ${esc(r.muted)}</div>` : ""}
    </div>
    <div class="lt-act">${openBtn(r, stake)}<button class="btn sm ghost" data-log='${esc(JSON.stringify(log))}'>Log</button></div>
    <details class="lt-more" data-ltk="${esc(k)}"${OPEN.has(k) ? " open" : ""}><summary class="tiny">${r.sized ? `Book: ${r.levels.length} price${r.levels.length > 1 ? "s" : ""}` : "Book"}</summary>${bookHtml(r)}</details>
  </div>`;
}

export function liveTakesHtml() {
  const now = Date.now();
  const base = liveRows(S.edges, { ...LF, venue: "All", league: "All", minSize: 0, within: 0, minEv: 0 }, now).rows;
  const leagues = ["All", ...new Set(base.map((e) => e.league))];
  if (!leagues.includes(LF.league)) LF.league = "All";
  const { rows, total, hidden, thin, later } = liveRows(S.edges, LF, now);
  for (const r of rows) { const k = fastKey(r); if (SEEN[k] == null) SEEN[k] = first ? 0 : now; }      // what was there when the page opened is not "new"
  if (rows.length || S.status) first = first && !rows.length && !(S.edges || []).length;              // the baseline is the first board that has loaded
  const sel = (key, opts, name) => `<label class="ed-sel"><span>${name}</span><select data-lt="${key}">${opts.map(([v, l]) => `<option value="${esc(String(v))}" ${String(LF[key]) === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
  const sized = rows.filter((r) => r.sized), tot = sized.reduce((s, r) => s + r.fill.exp, 0), stake = sized.reduce((s, r) => s + r.fill.stake, 0);
  const bar = `${LF.minSize > 0 ? `$${LF.minSize}+ ` : ""}at ${pc(LF.minEv, 0)}+ EV${LF.within > 0 ? `, starting within ${LF.within} h` : ""}`;
  const set = (k, v, txt) => `<button class="link tiny" data-ltset="${k}:${v}">${txt}</button>`;
  const cut = [later ? `${later} more start later ${set("within", 0, "show")}` : "", thin ? `${thin} too thin or not read ${set("minSize", 0, "show")}` : "",
    hidden ? `${hidden} under the EV bar or filtered out` : ""].filter(Boolean).join(" · ");
  return `<div class="lt-head tiny">${freshHtml()} · updates by itself</div>
    <div class="ed-filters six">${sel("within", WITHINS, "Starts")}${sel("minSize", SIZES, "Money there")}${sel("minEv", EVS.map((m) => [m, `${m * 100}%+ EV`]), "Bet down to")}${sel("sort", SORTS, "Sort")}${sel("venue", [["All", "All venues"], ...Object.entries(EXCH)], "Venue")}${sel("league", leagues.map((l) => [l, l === "All" ? "All leagues" : l]), "League")}</div>
    <div class="tiny muted" style="margin:0 2px 8px"><b>${rows.length}</b> with ${bar}${sized.length ? `: ${usd(stake)} to bet, ≈ ${money(tot)} expected` : ""}${cut ? `<br>${cut}` : ""}</div>
    ${rows.length ? `<div class="lt-list">${rows.slice(0, 150).map((r) => rowHtml(r, now)).join("")}</div>`
      : `<div class="empty"><h3>Nothing with ${bar} right now</h3>${later ? `${later} real one${later > 1 ? "s" : ""} start later: ${set("within", 0, "show them")}. ` : ""}${thin ? `${thin} beat the bar with too little money behind them. ` : ""}${!later && !thin && total ? `${total} exchange price${total > 1 ? "s" : ""} beat the fair by less: lower "Bet down to". ` : ""}This page fills as exchange prices fall behind the sharp books.</div>`}
    <p class="note tiny" style="margin:12px 2px 0">Every price here is an order someone left on Novig, ProphetX, Kalshi or Polymarket that costs less than the sharp books' no-vig fair. "Bet $X" is what the book holds with every dollar still at your EV bar or better, and the price shown is what that whole stake gets. A cent or two sitting at a great price is ignored (Polymarket's best offer is often that), and rows without at least your "Money there" amount are counted above, not listed. The default is games starting within ${WITHIN_H} hours: far-off edges tend to be gone, or to have been wrong, by game time. The slip link opens the app; you confirm the bet there, then tap Log.</p>`;
}

export function bindLiveTakes(el, rerender) {
  $$("[data-lt]", el).forEach((s) => s.onchange = () => {
    const k = s.dataset.lt;
    LF[k] = k === "minEv" || k === "minSize" || k === "within" ? +s.value : s.value;
    keep(); rerender();
  });
  $$("[data-ltset]", el).forEach((b) => b.onclick = () => { const [k, v] = b.dataset.ltset.split(":"); LF[k] = +v; keep(); rerender(); });
  $$("details[data-ltk]", el).forEach((d) => d.ontoggle = () => { if (d.open) OPEN.add(d.dataset.ltk); else OPEN.delete(d.dataset.ltk); });
  clearInterval(tick);          // the read's age counts up between passes
  tick = setInterval(() => {
    const ns = $$("[data-ltage]");
    if (!ns.length) { clearInterval(tick); return; }
    ns.forEach((n) => { n.textContent = ageTxt(n.dataset.ltage); });
  }, 1000);
}
