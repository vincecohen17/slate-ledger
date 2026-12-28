// Today: what can be bet now and where the day's money stands, built from what the other screens already hold.
import { S, loadProps } from "../store.js";
import { esc, bookLogo, money, fmtTime, fmtWhen, todayPT, odds, prob, pct } from "../util.js";
import { projectedCard, betLegs } from "../projected.js";
import { walletAll, accountName } from "../wallet.js";
import { fundState } from "../arbfund.js";
import { gameDay } from "./analysis.js";
import { provenFor, kindOf } from "../proven.js";
import { legEv, bookWhere } from "../fast.js";
import { foundList } from "../found.js";
import { accountOf } from "../wallet.js";
import { REGIONS, regionState, venueOk } from "../region.js";
import { saveSettings } from "../store.js";

const OPEN = ["open", "pending", undefined, null];
const arbMin = () => S.settings?.arbMin ?? 0.03;
const soon = (o) => new Date(o.commence) > new Date();
const head = (title, href, link) => `<div class="td-head"><h3>${title}</h3>${href ? `<a href="${href}">${link} →</a>` : ""}</div>`;
const none = (text) => `<div class="td-none">${text}</div>`;

// arbs and middles that passed every check; "act" = at or past the arb bar, or a middle that can't lose
export function todayOpps() {
  const ok = (S.opps || []).filter((o) => soon(o) && o.confirmed && !o.suspect);
  const act = ok.filter((o) => (o.kind === "arb" && o.profit >= arbMin() - 1e-9) || (o.kind === "middle" && o.free))
    .sort((a, b) => (b.free ? 1 : 0) - (a.free ? 1 : 0) || (b.profit ?? b.worst ?? 0) - (a.profit ?? a.worst ?? 0));
  const small = ok.filter((o) => o.kind === "arb" && o.profit < arbMin() - 1e-9).sort((a, b) => b.profit - a.profit);
  return { act, small, unv: (S.opps || []).filter((o) => soon(o) && !o.confirmed && !o.suspect).length };
}
// edges the rules keep, priced by the market (not our model or a one-sided estimate); one row per player or team market:
// the best of its venues and alternate numbers (a ladder of one prop is one opinion)
export function keptEdges() {
  const seen = new Set();
  return (S.edges || []).filter((e) => soon(e) && !e.muted && !e.avoid && !e.model && !e.est && !["below", "beyond"].includes(e.supBand))
    .sort((a, b) => (b.score ?? b.edge) - (a.score ?? a.edge))
    .filter((e) => { const k = `${e.gameId}|${(e.market || "").replace("alternate_", "").replace(/_alternate$/, "")}|${e.player || e.team || ""}`; return seen.has(k) ? false : seen.add(k); });
}
export const todayEdges = () => keptEdges().map((e) => ({ e, rec: provenFor(e, S.reports?.methods?.methods) })).filter((x) => x.rec);
const WHY = { lag: "⚡ venue behind a sharp move", move: "line moved toward it", static: "price gap, no move behind it", against: "market moved away" };
function edgeRow({ e, rec }) {
  return `<a class="card td-edge" href="#/bet/edges">
    ${bookLogo(e.book, e.bookName, 22)}
    <span class="col" style="gap:2px;min-width:0"><b class="td-lab">${esc(e.label)}</b>
      <span class="tiny muted ellip">${esc(e.bookName)} · ${esc(e.league || "")} ${fmtTime(e.commence)}${WHY[e.why?.k] ? ` · ${WHY[e.why.k]}` : ""}</span>
      <span class="tiny muted ellip" title="the record of this kind of edge, counted by game">${esc(rec.name)} on ${kindOf(e)}s: <span class="pos">${pct(rec.roi)}</span> over ${rec.games} games</span></span>
    <span class="col td-px"><b class="num">${e.pickem ? "pick'em" : odds(e.am)}</b>
      <span class="tiny muted">fair ${prob(e.fair)}${e.pickem && e.be != null ? ` · needs ${prob(e.be)}` : ""}</span>
      <span class="tiny"><span class="pos">edge ${pct(e.edge)}</span>${e.payEst ? ` <span class="pill" title="the app's payout for this pick is estimated: check it in the app">est. payout</span>` : ""}</span></span>
  </a>`;
}

// discounted pick'em lines (engine discounts.py): a promo line under the app's usual one, priced from the player's sharp line
const statName = (mk) => (mk || "").replace(/^(player|batter|pitcher)_/, "").replace(/_/g, " ").replace("yds", "yards").replace("reception", "receiving");
export const todayDisc = () => (S.disc?.items || []).filter((d) => soon(d) && venueOk(S.region, d.book));
function discRow(d) {
  const href = d.book === "prizepicks" && d.pp ? `https://app.prizepicks.com/?projections=${d.pp}` : `#/game/${d.gameId}`;
  return `<a class="card td-edge" href="${href}"${href.startsWith("http") ? ` target="_blank" rel="noopener"` : ""}>
    ${bookLogo(d.book, d.bookName, 22)}
    <span class="col" style="gap:2px;min-width:0"><b class="td-lab">${esc(d.player)} over ${d.point} ${esc(statName(d.market))}</b>
      <span class="tiny muted ellip">${esc(d.bookName || "")} · ${esc(d.league || "")} ${fmtTime(d.commence)} · usual line ${d.std}</span>
      <span class="tiny muted ellip">${esc(d.note || "check the payout in the app")}</span></span>
    <span class="col td-px"><b class="num">${prob(d.p, 1)}</b>
      <span class="tiny muted">needs ${prob(d.be, 1)}</span>
      <span class="tiny pos">+${(d.edge * 100).toFixed(1)} pts</span></span>
  </a>`;
}

function arbCard(o) {
  const tag = o.kind === "arb" ? `<span class="pill pos">arb +${(o.profit * 100).toFixed(2)}%</span>`
    : o.free ? `<span class="pill pos">no-risk middle +${((o.worst ?? 0) * 100).toFixed(1)}%</span>` : `<span class="pill s">middle · EV ${pct(o.ev)}</span>`;
  return `<a class="card td-arb" href="#/bet/arbs">
    <div class="row" style="justify-content:space-between;gap:8px;flex-wrap:wrap">${tag}<span class="tiny muted">${esc(o.league || "")} · ${esc(o.matchup || "")} · ${esc(fmtWhen(o.commence))}</span></div>
    ${o.legs.map((l) => `<div class="td-leg">${bookLogo(l.book, l.name, 22)}<span class="ellip">${esc(l.label)}${legEv(l) != null ? ` <span class="tiny ${legEv(l) >= 0.005 ? "pos" : legEv(l) <= -0.005 ? "neg" : "muted"}">EV ${pct(legEv(l))}</span>` : ""}</span><b class="num">${odds(l.am)}</b></div>${bookWhere(l) ? `<div class="tiny muted op-where">In the ${esc(l.name)} app: <b>${esc(bookWhere(l))}</b></div>` : ""}`).join("")}
    <div class="tiny muted">${o.verified?.ok ? `<span class="pos">✓ re-checked ${fmtTime(o.verified.at)}</span>` : o.scan ? `minute scan${o.why?.length ? `: check ${esc(o.legs.filter((l) => l.age == null).map((l) => l.name).join(" and "))}'s price first` : ", both read from their books just now"}` : "confirmed over several pulls"}${o.maxStake != null ? ` · fills about ${money(o.maxStake)}${o.kind === "arb" && o.maxProfit != null ? `, locks <b class="pos">${money(o.maxProfit)}</b>` : ""}` : ""}</div>
  </a>`;
}

function walletHtml() {
  const all = walletAll().filter((w) => w.tracked && (Math.abs(w.now || 0) >= 0.005 || w.bonus > 0.005)).sort((a, b) => (b.now || 0) - (a.now || 0));
  if (!all.length) return none(`No balances yet. Add a balance check-in on the <a href="#/ledger/wallet">Wallet</a> and each app's money shows here.`);
  const tot = all.reduce((x, w) => x + (w.now || 0), 0), F = fundState();
  return `<div class="td-wal">
    <a class="card td-w" href="#/ledger/wallet"><span class="td-all">Σ</span><span class="tiny muted">All apps</span><span class="v">${money(tot)}</span>
      <span class="tiny muted s">${F ? `arb fund ${money(F.value)}` : `${all.length} app${all.length > 1 ? "s" : ""}`}</span></a>
    ${all.map((w) => `<a class="card td-w" href="#/ledger/wallet">${bookLogo(w.venue, accountName(w.venue), 22)}<span class="tiny muted ellip">${esc(accountName(w.venue))}</span>
      <span class="v">${money(w.cash)}</span><span class="tiny muted s">${[w.openCash > 0.005 ? `${money(w.openCash)} in open bets` : "", !w.cashLike && w.bonus > 0.005 ? `${money(w.bonus)} bonus` : ""].filter(Boolean).join(" · ") || "&nbsp;"}</span></a>`).join("")}
  </div>`;
}

export function renderToday(el) {
  const { act, small, unv } = todayOpps();
  const edges = todayEdges(), nKept = keptEdges().length;
  const raw = [...S.bets.values()], pend = raw.filter((b) => b.status === "pending");
  for (const b of pend) for (const l of betLegs(b)) if (l.player && l.gameId) loadProps(l.gameId);      // prop rows the projection reads (as the Ledger does)
  const settledToday = raw.filter((b) => ["won", "lost", "push"].includes(b.status) && gameDay(b) === todayPT()).reduce((x, b) => x + (b.profit || 0), 0);
  const nSettled = raw.filter((b) => ["won", "lost", "push"].includes(b.status) && gameDay(b) === todayPT()).length;
  const promos = [...S.promos.values()].filter((p) => !p.used && !(p.expires && p.expires < todayPT()));
  const picks = [...S.picks.values()].filter((p) => OPEN.includes(p.status) && !["likely", "leg"].includes(p.tier));
  const disc = todayDisc();
  const nFound = foundList(S.found, { wallet: [...S.wallet.values()], promos: [...S.promos.values()], skip: S.settings?.foundSkip || {}, accountOf }).todo.length;
  const proj = pend.length ? projectedCard({ items: pend, title: "Projected profit on open bets", dayOf: gameDay, today: todayPT(), settledToday }) : "";
  const rg = regionState(S.settings, S.status);
  el.innerHTML = `
    <div class="rg-bar"><span class="muted">Where you are</span>${Object.entries(REGIONS).map(([k, r]) => `<button class="chip ${rg.want === k ? "on" : ""}" data-region="${k}">${r.name}</button>`).join("")}</div>
    ${rg.line ? `<div class="td-none rg-note">${esc(rg.line)}</div>` : ""}
    ${head(`Arbs now${act.length ? ` (${act.length})` : ""}`, "#/bet/arbs", act.length > 3 ? `All ${act.length}` : "Arbs & middles")}
    ${act.length ? `<div class="td-arbs">${act.slice(0, 3).map(arbCard).join("")}</div>` : ""}
    ${act.length && !small.length && !unv ? "" : none(`${act.length ? "" : `No arb at ${(arbMin() * 100).toFixed(0)}%+ or no-risk middle clears every check right now. `}${[
      small.length ? `${small.length} smaller arb${small.length > 1 ? "s" : ""} (best +${(small[0].profit * 100).toFixed(2)}%)` : "",
      unv ? `${unv} unverified: check both prices in the apps first` : ""].filter(Boolean).join(" · ")}${small.length || unv ? ` on the <a href="#/bet/arbs">Arbs tab</a>.` : ""}`)}
    ${head(`Best edges now${edges.length ? ` (${edges.length})` : ""}`, "#/bet/edges", "All edges")}
    ${edges.length ? `<div class="td-edges">${edges.slice(0, 5).map(edgeRow).join("")}</div>` : ""}
    ${edges.length > 5 || !edges.length ? none(edges.length ? `${edges.length - 5} more with a proven record on the <a href="#/bet/edges">Edges tab</a>.`
      : `No edge of a kind with a proven record right now (the bar the phone alerts use)${nKept ? `. ${nKept} unproven on the <a href="#/bet/edges">Edges tab</a>` : ""}.`) : ""}
    ${disc.length ? `${head(`Discounted now (${disc.length})`)}
    <div class="td-edges">${disc.slice(0, 6).map(discRow).join("")}</div>
    <div class="tiny muted" style="margin-top:6px">Pick'em lines an app cut for a promo. Our chance comes from the sharp books' line for the player; "needs" is a pick's break-even in a standard two-pick entry.</div>` : ""}
    ${head(`Open bets${pend.length ? ` (${pend.length})` : ""}`, "#/ledger", "Ledger")}
    ${proj || none(`No open bets${nSettled ? ` · settled today: <b class="${settledToday >= 0 ? "pos" : "neg"}">${money(settledToday)}</b> over ${nSettled} bet${nSettled > 1 ? "s" : ""}` : ""}.`)}
    ${head("Wallet", "#/ledger/wallet", "Wallet")}
    ${walletHtml()}
    ${head("To use")}
    <div class="td-links">
      <a class="card td-link" href="#/promos"><span><b>${promos.length}</b> promo${promos.length === 1 ? "" : "s"} waiting${nFound ? ` · <b class="pos">${nFound} new from email</b>` : ""}</span><span class="muted">→</span></a>
      <a class="card td-link" href="#/picks"><span><b>${picks.length}</b> open pick${picks.length === 1 ? "" : "s"}</span><span class="muted">→</span></a>
    </div>`;
  el.querySelectorAll("[data-region]").forEach((b) => b.onclick = () => {          // his own switch; the engine follows on its next run
    if (b.dataset.region !== rg.want) saveSettings({ region: b.dataset.region });
  });
}
