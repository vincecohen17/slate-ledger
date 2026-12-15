// Edges > Take orders (Dec 14, Vince: "spot the most +EV bets on sites where humans make the orders"): resting orders on
// the peer-to-peer exchanges (Novig, ProphetX, Kalshi, Polymarket US) that beat the sharp no-vig fair right now, ranked by
// what they're worth at the size actually on offer. Built from the board's edges (S.edges), so it needs no extra pulls;
// Polymarket's size comes from its own order book for the top ones (engine/polydepth.py).
import { S } from "../store.js";
import { esc, bookLogo, money, kUsd, $$ } from "../util.js";
import { edgeCard } from "./common.js";

const EXCH = { novig: "Novig", prophetx: "ProphetX", kalshi: "Kalshi", polymarket_us: "Polymarket US" };
const TF = { venue: "All", league: "All", min: 0.02, sort: "dollars", kind: "All", hideLosing: false };
const isLine = (e) => !/^(player|batter|pitcher)_/.test(e.market || "");
const cost = (e) => e.cost ?? (e.am > 0 ? 100 / (e.am + 100) : -e.am / (-e.am + 100));
const evOf = (e) => e.ev ?? e.edge / cost(e);
const worth = (e) => (e.avail != null ? evOf(e) * Math.min(e.avail, 1000) : null);     // expected $ at the size on offer (capped at $1k)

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
  let items = all.filter((e) => (TF.venue === "All" || e.book === TF.venue) && (TF.league === "All" || e.league === TF.league) &&
    evOf(e) >= TF.min && (TF.kind === "All" || (TF.kind === "Lines" ? isLine(e) : !isLine(e))) && !(TF.hideLosing && e.muted && !e.policy));
  items = items.sort(TF.sort === "ev" ? (a, b) => evOf(b) - evOf(a)
    : (a, b) => (worth(b) ?? -1) - (worth(a) ?? -1) || evOf(b) - evOf(a));
  const chip = (k, v, label, extra = "") => `<button class="chip ${TF[k] === v ? "on" : ""}" data-tk="${k}" data-v="${esc(String(v))}">${extra}${esc(label)}</button>`;
  const sized = items.filter((e) => e.avail != null), tot = sized.reduce((s, e) => s + worth(e), 0);
  const head = (e) => {
    const w = worth(e);
    return `<div class="row tiny" style="justify-content:space-between;gap:6px;margin:0 2px 4px">
      <span><b class="pos">+${(evOf(e) * 100).toFixed(1)}% EV</b> taking it now</span>
      <span class="muted">${e.avail != null ? `${kUsd(e.avail)} on offer · ≈ <b class="${w > 0 ? "pos" : ""}">${money(w)}</b> expected${e.avail > 1000 ? " on $1k" : ""}` : `size unknown: check the app`}</span></div>
      ${e.muted ? `<div class="tiny warn" style="margin:0 2px 4px">Our record: ${esc(e.muted)}${e.policy ? " (off by rule)" : " (this kind has lost to its fair)"}</div>` : ""}`;
  };
  return `<p class="note">Resting orders on the person-to-person exchanges, where other bettors set the prices, that beat the sharp no-vig fair right now. Take one and you're buying from someone who priced it wrong. Ranked by what it's worth at the size actually on offer (capped at $1k). The fair comes from the sharp books and the market consensus, not our model. Prices include fees, and Polymarket's size comes from its order book for the top ones. Each card's Log button records the take at that price.</p>
    <div class="bar">${chip("venue", "All", "All venues")}${Object.entries(EXCH).map(([k, n]) => chip("venue", k, n, bookLogo(k, n, 14))).join("")}</div>
    <div class="bar" style="margin-top:0">${leagues.map((l) => chip("league", l, l)).join("")}<span class="spacer"></span>${["All", "Lines", "Props"].map((k) => chip("kind", k, k)).join("")}</div>
    <div class="bar" style="margin-top:0">${[0.01, 0.02, 0.03, 0.05].map((m) => chip("min", m, `${m * 100}%+ EV`)).join("")}<span class="spacer"></span>
      ${chip("sort", "dollars", "Most $ expected")}${chip("sort", "ev", "Highest EV %")}<span class="spacer"></span>
      <button class="chip ${TF.hideLosing ? "on" : ""}" data-tkhide="1">Hide kinds our record says lose</button></div>
    <div class="tiny muted" style="margin:4px 2px 10px">${items.length} open${sized.length ? ` · ${sized.length} with a known size, worth ≈ ${money(tot)} if you took them all` : ""}</div>
    ${items.length ? `<div class="grid tight">${items.slice(0, 120).map((e) => `<div>${head(e)}${edgeCard(e)}</div>`).join("")}</div>`
      : `<div class="empty"><h3>Nothing over the bar right now</h3>Lower the minimum EV or check back after the next pull. Orders that beat the sharp number get taken fast, usually within minutes of a line move.</div>`}`;
}

export function bindTakes(el, rerender) {
  $$("[data-tk]", el).forEach((b) => b.onclick = () => { const k = b.dataset.tk, v = b.dataset.v; TF[k] = k === "min" ? +v : v; rerender(); });
  $$("[data-tkhide]", el).forEach((b) => b.onclick = () => { TF.hideLosing = !TF.hideLosing; rerender(); });
}
