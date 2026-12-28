import { marketMoves, marketDriven, whyRecord, steamItems, steamList } from "./market.js";
import { S, testAlert, saveOppCheck, saveSettings } from "../store.js";
import { esc, bookLogo, am, pct, prob, fmtTime, fmtWhen, money, centsTag, toast, kUsd, $$, odds } from "../util.js";
import { edgeCard, bindLog, fold, openBtn } from "./common.js";
import { arbSheet } from "../arbs.js";
import { fundStake } from "../arbfund.js";
import { makersHtml, bindMakers } from "./makers.js";
import { takesHtml, bindTakes, takeItems } from "./takes.js";
import { liveTakesHtml, bindLiveTakes, liveCount } from "./livetakes.js";
import { teasersHtml } from "./teasers.js";
import { tabOf, slugOf } from "../nav.js";
import { offNote, venueOk } from "../region.js";
import { legEv, valueLeg, verNote, bookWhere } from "../fast.js";

const F = { league: "All", type: "All", min: 0.015, venue: "All", logic: "All", tab: "opps" };
// each tab has its own link (#/bet/arbs, #/bet/edges, ...) so a phone alert or a bookmark lands on it
const bindTabs = (el) => $$("[data-tab]", el).forEach((b) => b.onclick = () => { F.tab = b.dataset.tab; const h = `#/bet/${slugOf(F.tab)}`; if (location.hash === h) renderEdges(el); else location.hash = h; });

// arbs and middles across your venues (all-in prices), with the stake split for a chosen total
let oppTotal = 100;
let OPPS = [];
const availPill = (l, stake) => l.avail == null ? (l.book === "polymarket_us" ? ` <span class="pill warn" title="Polymarket didn't say how much is on offer and its book wasn't read: it can hold only cents. Check the app">size unknown</span>` : l.exch ? ` <span class="pill" title="an exchange: the price shown is the best one on offer, often only for a small amount. A bigger stake can fill at worse prices; check the price for your size before placing">price moves with size</span>` : "")
  : ` <span style="text-transform:none" class="pill ${stake != null && stake > l.avail ? "neg" : l.avail < 25 ? "warn" : ""}" title="what the exchange has on offer at this exact price right now; past it you fill at worse prices">${kUsd(l.avail)} at this price</span>`;
// a leg's age now: its age at publish (l.age) plus the time since the board was published (o.at)
const legAge = (o, l) => (l.age || 0) + (o.at ? Math.max(0, (Date.now() - Date.parse(o.at)) / 60000) : 0);
const agoTxt = (iso) => { const sec = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000)); return sec < 90 ? `${sec} s ago` : `${Math.round(sec / 60)} min ago`; };
const ageTxt = (a) => a == null ? "" : a < 1 ? "just pulled" : a < 60 ? `${Math.round(a)} min old` : `${(a / 60).toFixed(1)} h old`;
setInterval(() => {
  for (const el of document.querySelectorAll(".op-age[data-at]")) {
    if (!el.dataset.at) continue;
    const a = legAge({ at: el.dataset.at }, { age: +el.dataset.a });
    el.textContent = ageTxt(a);
    el.classList.toggle("neg", a > 5);
  }
}, 30000);
function oppCard(o) {
  OPPS.push(o);
  const tot = oppTotal, st = o.stakes.map((x) => x * tot);
  const ret = o.legs.map((l, i) => st[i] * l.dec);
  const head = (o.live ? `<span class="pill neg">LIVE</span> ` : "") + (o.scan ? `<span class="pill s" title="Found by the minute scan: the exchange side was read from its own book ${agoTxt(o.at)}. The board's next full pull will list it like any other arb.">minute scan</span> ` : "") + (o.kind === "arb" ? `<span class="pill pos">arb +${(o.profit * 100).toFixed(2)}%</span>`
    : o.free ? `<span class="pill pos">no-risk middle · +${(o.worst * 100).toFixed(1)}% either way</span>` : `<span class="pill s">middle · EV ${pct(o.ev)}</span>`);
  // one sportsbook leg against an exchange leg: the sportsbook goes first (its price is the one that vanishes)
  const vleg = valueLeg(o.legs);
  const first = o.legs.length === 2 && o.legs.filter((l) => l.exch).length === 1 ? o.legs.findIndex((l) => !l.exch) : -1;
  return `<div class="card op-card ${o.suspect ? "op-sus" : ""}">
    <div class="row" style="justify-content:space-between;gap:8px;flex-wrap:wrap">${head}<span class="tiny muted">${esc(o.league)} · ${esc(o.matchup)}</span></div>
    <div class="tiny op-when"><b>${esc(fmtWhen(o.commence))}</b></div>
    ${o.suspect ? `<div class="tiny neg" style="margin-top:4px">Too good to be true? A leg is far from the sharp fair: check the venue's rules (void on DNP, overtime) and that the price is live before placing either side.</div>` : ""}
    <div class="col" style="gap:6px;margin-top:8px">${o.legs.map((l, i) => `<div class="op-leg">${bookLogo(l.book, l.name, 22)}<span class="col" style="gap:0;min-width:0"><b class="op-lab">${esc(l.label)}</b><span class="tiny muted">${first === i ? `<span class="pill s" title="Sportsbook prices change without notice and the exchange side usually holds for a moment: place this leg first, then take the other at the best price there">place first</span> ` : ""}${esc(l.name)}${l.fair != null ? ` · fair ${prob(l.fair)}` : ""}${legEv(l) != null ? ` · <span class="${legEv(l) >= 0.005 ? "pos" : legEv(l) <= -0.005 ? "neg" : ""}" title="This leg by itself at our fair: what it returns per dollar if you bet only this side">EV ${pct(legEv(l))}</span>` : ""}${vleg === i ? ` <span class="pill pos" title="At our fair the value of this pair sits on this side. Betting only this leg keeps that edge and takes the risk; betting both locks the smaller, certain profit.">value side</span>` : ""}${l.age != null ? ` · <span class="op-age ${legAge(o, l) > 5 ? "neg" : ""}" data-a="${l.age}" data-at="${esc(o.at || "")}" title="how long ago we pulled this price (keeps counting while the page is open)">${ageTxt(legAge(o, l))}</span>` : ""}${bookWhere(l) ? `<span class="op-where" title="The market and line as ${esc(l.name)}'s own page names them. The same bet can sit in another of its markets at another price: this is the one this price is from.">In the app: <b>${esc(bookWhere(l))}</b></span>` : ""}</span>
        <span class="tiny op-hold">${l.holdTo != null ? `works to <b class="num">${odds(l.holdTo)}</b>${centsTag(l.holdTo, l.book) ? ` (${centsTag(l.holdTo, l.book)})` : ""}` : ""}${availPill(l, st[i])}</span></span>
      <span class="col" style="align-items:flex-end;gap:0"><b class="num">${odds(l.am)}</b>${centsTag(l.am, l.book) ? `<span class="tiny muted">${centsTag(l.am, l.book)} in app</span>` : ""}</span><span class="col" style="align-items:flex-end;gap:3px"><span class="num op-stake">${money(st[i])}</span>${openBtn(l, st[i])}</span></div>`).join("")}</div>
    ${o.moving ? `<div class="tiny neg" style="margin-top:6px"><b>Market on the move:</b> ${esc(o.moving)} in the last 45 min. Gaps like this usually close within minutes (one venue catches up or its order gets taken): check both prices in the apps before placing either leg.</div>`
      : o.legs.some((l) => legAge(o, l) > 5) ? `<div class="tiny neg" style="margin-top:6px">Some prices here are over 5 minutes old: check both legs are still up at these prices before placing either one.</div>` : ""}
    <div class="tiny" style="margin-top:8px">${o.kind === "arb"
      ? `Either way you get back about <b>${money(Math.min(...ret))}</b> on ${money(tot)}: <b class="pos">${money(Math.min(...ret) - tot)}</b> locked.`
      : `If one side wins: ${money(Math.min(...ret) - tot)}. If the result lands ${o.window[0]} to ${o.window[1]} (about ${prob(o.pMiddle)}): <b class="pos">${money(ret[0] + ret[1] - tot)}</b>. Expected <b class="${o.ev >= 0 ? "pos" : "neg"}">${money(o.ev * tot * o.stakes[0] * o.legs[0].dec)}</b>.`}</div>
    ${o.maxStake != null ? `<div class="tiny ${o.thin ? "neg" : "muted"}" style="margin-top:6px">${o.thin ? "Thin: " : ""}at these prices the exchanges fill about <b>${money(o.maxStake)}</b> in all${o.kind === "arb" ? ` (locks <b class="pos">${money(o.maxProfit)}</b>)` : ""}${tot > o.maxStake + 0.5 ? `; past that the price gets worse` : ""}.</div>` : ""}
    ${o.verified ? `<div class="tiny ${o.verified.ok ? "pos" : "neg"}" style="margin-top:6px">${o.verified.ok ? "✓" : "✗"} Re-checked live at ${new Date(o.verified.at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" })}: ${o.verified.ok ? "both prices were there" : esc(o.verified.why || "gone")}.${o.verified.ok && verNote(o).text ? ` <span class="${verNote(o).feed.length ? "neg" : ""}">${esc(verNote(o).text)}.</span>` : ""}</div>` : ""}
    ${o.why?.length ? `<div class="tiny op-why" style="margin-top:6px"><b>Check first:</b> ${o.why.map(esc).join(" · ")}</div>` : o.scan ? (o.verified ? "" : `<div class="tiny pos" style="margin-top:6px">✓ Both sides read from the exchanges' own books ${agoTxt(o.at)}.</div>`) : o.confirmed ? `<div class="tiny pos" style="margin-top:6px">✓ Confirmed: held for ${o.pulls} pulls (${Math.round(o.seenMin || 0)} min), fresh book prices, no borrowed venue prices${o.trust != null && o.trust < 1 ? `, ${Math.round(o.trust * 100)}% real on your checks` : ""}.</div>` : ""}
    ${checked.has(o.key) ? `<div class="tiny muted" style="margin-top:6px">Thanks: your check (${esc(checked.get(o.key))}) trains which venues and markets to trust.</div>`
      : o.key ? `<div class="row tiny" style="gap:6px;margin-top:6px;flex-wrap:wrap;align-items:center"><span class="muted">Did you check it?</span><button class="btn sm ghost" data-opreal="${OPPS.length - 1}">✓ Both legs were there</button>${o.legs.map((l) => `<button class="btn sm ghost" data-opfake="${OPPS.length - 1}|${esc(l.book)}">✗ ${esc(l.name)} wasn't</button>`).join("")}</div>` : ""}
    ${(() => { const fs = fundStake(o); if (!fs) return ""; return fs.total >= 5 ? `<div class="tiny" style="margin-top:6px">Arb fund: stake <b class="num">${money(fs.total)}</b> (${o.legs.map((l, i) => `${esc(l.name)} ${money(fs.total * o.stakes[i])}`).join(" + ")}) to lock <b class="pos">${money(fs.total * o.profit)}</b>.</div>` : `<div class="tiny muted" style="margin-top:6px">Arb fund: ${esc(fs.why || "nothing to stake")}.</div>`; })()}
    <div class="row" style="justify-content:flex-end;gap:6px;margin-top:8px">${(() => { const fs = fundStake(o); return fs && fs.total >= 5 && Math.abs(tot - fs.total) > 1 ? `<button class="btn sm ghost" data-opmax="${fs.total}" title="split what the arb fund can stake at both venues">Size to the fund</button>` : ""; })()}${o.maxStake != null && Math.abs(tot - o.maxStake) > 1 && o.maxStake >= 10 ? `<button class="btn sm ghost" data-opmax="${Math.floor(o.maxStake)}" title="split the most these prices fill">Size to ${money(Math.floor(o.maxStake))}</button>` : ""}<button class="btn sm ghost" data-arb="${OPPS.length - 1}" title="log both legs as one ${o.kind} in the ledger">Log both legs</button></div></div>`;
}
let alertsOpen = false;
function alertsCard() {
  const a = S.alerts;
  if (!a?.topic) return `<div class="card note">Phone alerts get set up on the next engine run (a minute or two); then this shows how to turn them on.</div>`;
  const qs = (h) => `${((h + 11) % 12) + 1} ${h < 12 ? "AM" : "PM"}`;
  return `<div class="card col" style="gap:8px"><div class="row" style="justify-content:space-between;gap:8px;flex-wrap:wrap"><b>📲 Phone alerts</b>
      <span class="row" style="gap:6px"><button class="btn sm" id="al-test">Send a test</button><button class="btn sm ghost" id="al-how">${alertsOpen ? "Hide" : "How to turn on"}</button></span></div>
    <div class="tiny muted">No-risk middles alert right away, loudest. Arbs (3%+), middles (2%+ EV) and strong new edges too; edges stay quiet ${qs(a.quietStart)} to ${qs(a.quietEnd)}.</div>
    ${alertsOpen ? `<ol class="small" style="margin:4px 0 0 18px;padding:0;line-height:1.6">
      <li>Install the free <b>ntfy</b> app (App Store or Google Play).</li>
      <li>Tap <b>+</b> (Subscribe to topic), type this topic exactly, and keep the server as ntfy.sh:<div class="row" style="gap:6px;margin:4px 0"><code class="al-topic">${esc(a.topic)}</code><button class="btn sm ghost" id="al-copy">Copy</button></div></li>
      <li>Allow notifications for ntfy when your phone asks (iPhone: Settings › Notifications › ntfy › Allow).</li>
      <li>iPhone: in Settings › Notifications › ntfy, turn on <b>Lock Screen</b>, <b>Banners</b> and <b>Time Sensitive</b>, and check no Focus mode is silencing it.</li>
      <li>Close the ntfy app (iPhone shows no banner for the app that's open), then tap <b>Send a test</b> above: it should buzz within a few seconds.</li></ol>
      <div class="tiny muted">The topic name is the only key, so keep it to yourself. On a computer you can also open <a href="https://ntfy.sh/${encodeURIComponent(a.topic)}" target="_blank" rel="noopener">ntfy.sh/${esc(a.topic.slice(0, 14))}…</a> in a browser.</div>` : ""}
  </div>`;
}
const checked = new Map();     // opp key -> what was reported this session
// the smallest arb worth acting on (Vince's target since Nov 17: 3%); smaller ones fold under a toggle
const arbMin = () => S.settings?.arbMin ?? 0.03;
function oppsHtml() {
  const all = (S.opps || []).filter((o) => new Date(o.commence) > new Date() && (F.league === "All" || o.league === F.league));
  const L = all.filter((o) => o.confirmed), U = all.filter((o) => !o.confirmed);
  const arbsAll = L.filter((o) => o.kind === "arb"), arbs = arbsAll.filter((o) => o.profit >= arbMin() - 1e-9), small = arbsAll.filter((o) => o.profit < arbMin() - 1e-9), free = L.filter((o) => o.kind === "middle" && o.free && !o.suspect), mids = L.filter((o) => o.kind === "middle" && !(o.free && !o.suspect));
  const lo = (S.live?.opps || []).filter((o) => (F.league === "All" || o.league === F.league) && !o.suspect);
  const liveAt = S.live?.updated ? Math.round((Date.now() - new Date(S.live.updated)) / 60000) : null;
  return `<div class="row" style="gap:8px;align-items:center;flex-wrap:wrap;margin:10px 0 10px"><span class="small">Split a total of</span><input id="op-tot" inputmode="decimal" value="${oppTotal}" style="width:90px"><span class="tiny muted">stakes below are for this total; venues round to cents</span></div>
    ${fold("arb-how", "How arbs and middles work", `<p class="note" style="margin:0">An <b>arb</b> takes both sides at two venues for less than the payout: profit whatever happens. A <b>middle</b> takes both sides at different numbers: you lose a little if one side wins and win both if the result lands between; a <b>no-risk middle</b> can't lose either way. Prices move in seconds: place the leg on the exchange (or the one most likely to move) first, at your full size, and only then the other. "Works to" is the worst price each leg can get before the deal is gone.</p>`)}
    ${free.length ? `<div class="sec-title">No-risk middles (${free.length})<span class="line"></span></div><div class="grid">${free.map(oppCard).join("")}</div>` : ""}
    <div class="sec-title">Arbs (${arbs.length})<span class="line"></span></div>
    ${S.scanAt && Date.now() - Date.parse(S.scanAt) < 180000 ? `<div class="tiny muted" style="margin:-4px 0 8px">Minute scan on: ${S.scanN ?? 0} sides closest to an arb re-read from the exchanges ${agoTxt(S.scanAt)}${arbsAll.some((o) => o.scan) ? "" : "; none crossing now"}.</div>` : ""}
    <div class="row" style="gap:6px;align-items:center;flex-wrap:wrap;margin:-2px 0 10px"><span class="tiny muted">Show arbs from</span>${[0.01, 0.02, 0.03, 0.04].map((m) => `<button class="chip ${Math.abs(arbMin() - m) < 1e-9 ? "on" : ""}" data-amin="${m}">${Math.round(m * 100)}%+</button>`).join("")}<span class="tiny muted">3%+ arbs have run about 40 a day since Nov 6, stay up longer (44 min median) and fill deeper; 95% are props, mostly Bovada vs Novig</span></div>
    ${arbs.length ? `<div class="grid">${arbs.map(oppCard).join("")}</div>` : `<div class="card note">None at ${Math.round(arbMin() * 100)}%+ right now${small.length ? `; ${small.length} smaller below` : ""}.</div>`}
    ${small.length ? `<button class="btn sm ghost" id="op-small" style="margin-top:8px">${F.showSmall ? "Hide" : "Show"} ${small.length} arb${small.length === 1 ? "" : "s"} under ${Math.round(arbMin() * 100)}%</button>${F.showSmall ? `<div class="grid" style="margin-top:10px;opacity:.85">${small.map(oppCard).join("")}</div>` : ""}` : ""}
    <div class="sec-title">${free.length ? "Other middles" : "Middles"} (${mids.length})<span class="line"></span></div>${mids.length ? `<div class="grid">${mids.map(oppCard).join("")}</div>` : `<div class="card note">None open right now.</div>`}
    ${U.length ? `<div class="sec-title">Unverified (${U.length})<span class="line"></span></div>
      <p class="note">Found in the feed but not confirmed: seen on one pull only, a book price that hasn't updated in 30+ minutes, a DK Predictions or FanDuel Predicts price borrowed from its sportsbook (the app may not list the market), too good to be true, or thin. Each says why. These are what didn't pan out last week, so they're not alerted. When you check one, tap what you found: the engine learns which venues and markets to trust.</p>
      <button class="btn sm ghost" id="op-unv">${F.showUnv ? "Hide them" : "Show them"}</button>
      ${F.showUnv ? `<div class="grid" style="margin-top:10px;opacity:.9">${U.slice(0, 60).map(oppCard).join("")}</div>` : ""}` : ""}
    ${lo.length ? fold("arb-live", `${lo.length} in-play pair${lo.length === 1 ? "" : "s"} hidden (usually a stale line)`, `<p class="note" style="margin:0 0 8px">From in-play prices${liveAt != null ? `, pulled ${liveAt <= 0 ? "just now" : `${liveAt} min ago`}` : ""}. Hidden by default (Dec 24): during a game one venue's line is usually just behind the play, and apps suspend markets on every big play. If you do take one, open both apps and check both prices before placing either leg.</p>
      <div class="grid">${lo.map(oppCard).join("")}</div>`) : ""}
    <div style="margin-top:18px">${alertsCard()}</div>`;
}
const isLine = (e) => !/^(player|batter|pitcher)_/.test(e.market || "");

// the playbook (engine/playbook.py): what the graded record says to lean on and skip right now, rebuilt every run
function playbookCard() {
  const P = S.reports?.playbook;
  if (!P || !(P.lean?.length || P.avoid?.length)) return "";
  const cell = (c, good) => `<span class="pill ${good ? "pos" : "neg"}" title="${esc(`${c.dimName}: ${c.k} · ${c.n} graded over ${c.games ?? "?"} games · ROI ${pct(c.roi)}${c.roiR != null ? `, lately ${pct(c.roiR)}` : ""}${c.roiT != null ? ` · t ${c.roiT} (clustered by game)` : ""}`)}">${esc(c.k)} <b>${pct(c.roiR ?? c.roi)}</b></span>`;
  const rules = P.rules || [];
  return `<div class="card pb-card" style="margin:6px 0 10px"><div class="row" style="justify-content:space-between;gap:8px;flex-wrap:wrap"><b>What's working now</b><span class="tiny muted">rebuilt every pull from ${S.reports?.edgecard?.n?.toLocaleString?.() || "the"} graded edges · ROI shown is lately (recent days weighted most)</span></div>
    <div class="tiny muted" style="margin-top:6px">Lean on</div><div class="row" style="gap:6px;flex-wrap:wrap;margin-top:3px">${(P.lean || []).slice(0, 8).map((c) => cell(c, true)).join("")}</div>
    <div class="tiny muted" style="margin-top:8px">Skip</div><div class="row" style="gap:6px;flex-wrap:wrap;margin-top:3px">${(P.avoid || []).slice(0, 8).map((c) => cell(c, false)).join("")}</div>
    ${rules.length ? `<ul class="pb-rules small">${rules.slice(0, F.pbMore ? 20 : 2).map((r) => `<li>${esc(r.text)}</li>`).join("")}</ul>${rules.length > 2 ? `<button class="btn sm ghost" id="pb-more">${F.pbMore ? "Fewer" : `All ${rules.length} rules`}</button>` : ""}` : ""}</div>`;
}

export function renderEdges(el, slug) {
  if (slug) F.tab = tabOf(slug);
  const allE = [...S.edges, ...(S.live?.edges || [])];
  const leagues = ["All", ...new Set(allE.map((e) => e.league))];
  const venues = ["All", ...new Set(allE.map((e) => e.bookName))];
  const items = S.edges.filter((e) =>
    (F.logic === "All" || (F.logic === "Market-driven" && ["lag", "move"].includes(e.why?.k)) || (F.logic === "On the playbook" && e.lean && !e.avoid) || (F.logic === "Model backs it" && (e.supBand ? ["between", "near"].includes(e.supBand) : e.logic === "agrees"))) && (F.league === "All" || e.league === F.league) && (F.venue === "All" || e.bookName === F.venue) && e.edge >= F.min &&
    (F.type === "All" || (F.type === "Lines" && isLine(e)) || (F.type === "Props" && !isLine(e) && !e.pickem) || (F.type === "Pick'em" && e.pickem)) &&
    new Date(e.commence) > new Date(Date.now() - 5 * 60000));
  const bookOf = Object.fromEntries(S.edges.map((e) => [e.bookName, e.book]));
  const chips = (key, vals, fmt = (v) => v) => vals.map((v) => `<button class="chip ${F[key] === v ? "on" : ""}" data-f="${key}" data-v="${esc(v)}">${key === "venue" && bookOf[v] ? bookLogo(bookOf[v], v, 14) : ""}${esc(fmt(v))}</button>`).join("");
  const nOpp = (S.opps || []).filter((o) => new Date(o.commence) > new Date() && !o.suspect && o.confirmed && (o.kind !== "arb" || o.profit >= arbMin() - 1e-9)).length;      // in-play pairs are not counted: they sit under a closed fold (Dec 24)
  // in-play edges: the live board's top 150 plus each open game's own list, deduped, same filters as the pre-game list
  const lg = S.liveGames || new Map(), seen = new Set();
  const liveE = [...(S.live?.edges || []), ...[...lg.values()].flatMap((d) => d.final ? [] : d.edges || [])].filter((e) => {
    const k = `${e.gameId || e.id}|${e.market}|${e.side}|${e.point}|${e.player || ""}|${e.book}`;
    if (seen.has(k) || lg.get(e.gameId || e.id)?.final || !venueOk(S.region, e.book)) return false; seen.add(k);
    return (F.league === "All" || e.league === F.league) && (F.venue === "All" || e.bookName === F.venue) && e.edge >= F.min &&
      (F.type === "All" || (F.type === "Lines" && isLine(e)) || (F.type === "Props" && !isLine(e) && !e.pickem) || (F.type === "Pick'em" && e.pickem));
  }).sort((a, b) => (b.score ?? b.edge) - (a.score ?? a.edge));
  const tabs = `<div class="bar bet-tabs"><button class="chip ${F.tab === "opps" ? "on" : ""}" data-tab="opps">Arbs${nOpp ? ` <span class="pill pos">${nOpp}</span>` : ""}</button><button class="chip ${F.tab === "live" ? "on" : ""}" data-tab="live" title="Every exchange price beating the fair right now, with the book behind it">Live${(() => { const n = liveCount(); return n ? ` <span class="pill pos">${n}</span>` : ""; })()}</button><button class="chip ${F.tab === "edges" ? "on" : ""}" data-tab="edges">Edges</button><button class="chip ${F.tab === "takes" ? "on" : ""}" data-tab="takes">Take${(() => { const n = takeItems().filter((e) => (e.ev ?? 0) >= 0.03 && !e.muted).length; return n ? ` <span class="pill pos">${n}</span>` : ""; })()}</button><button class="chip ${F.tab === "makers" ? "on" : ""}" data-tab="makers">Make${S.reports?.makers?.nBarComp ? ` <span class="pill s">${S.reports.makers.nBarComp}</span>` : ""}</button><button class="chip ${F.tab === "teasers" ? "on" : ""}" data-tab="teasers">Teasers</button><span class="spacer"></span><a class="chip" href="#/lab" title="Build and price a parlay or a pick'em entry">Bet Lab →</a></div>`;
  if (offNote(S.region, F.tab)) {                 // away from California: nothing to take, make or pair there
    el.innerHTML = tabs + `<div class="empty"><h3>Off where you are</h3>${esc(offNote(S.region, F.tab))}<br><a href="#/bet/edges">Edges</a> lists what you can bet.</div>`;
    bindTabs(el);
    return;
  }
  if (F.tab === "teasers") {
    el.innerHTML = tabs + teasersHtml();
    bindTabs(el);
    return;
  }
  if (F.tab === "live") {
    el.innerHTML = tabs + liveTakesHtml();
    bindTabs(el);
    bindLiveTakes(el, () => renderEdges(el));
    bindLog(el);
    return;
  }
  if (F.tab === "takes") {
    el.innerHTML = tabs + takesHtml();
    bindTabs(el);
    bindTakes(el, () => renderEdges(el));
    bindLog(el);
    return;
  }
  if (F.tab === "makers") {
    el.innerHTML = tabs + makersHtml();
    bindTabs(el);
    bindLog(el);
    bindMakers(el, () => renderEdges(el));
    return;
  }
  if (F.tab === "opps") {
    OPPS = [];
    el.innerHTML = tabs + `<div class="bar" style="margin-top:0">${chips("league", ["All", ...new Set([...(S.opps || []), ...(S.live?.opps || [])].map((o) => o.league))])}</div>` + oppsHtml();
    bindTabs(el);
    $$("[data-f]", el).forEach((b) => b.onclick = () => { F[b.dataset.f] = b.dataset.v; renderEdges(el); });
    const t = el.querySelector("#op-tot"); if (t) t.onchange = () => { oppTotal = +t.value || 100; renderEdges(el); };
    $$("[data-opmax]", el).forEach((b) => b.onclick = () => { oppTotal = +b.dataset.opmax; renderEdges(el); toast(`Stakes split for ${money(oppTotal)}`); });
    $$("[data-arb]", el).forEach((b) => b.onclick = () => arbSheet({ ...OPPS[+b.dataset.arb], total: oppTotal }));
    const uv = el.querySelector("#op-unv"); if (uv) uv.onclick = () => { F.showUnv = !F.showUnv; renderEdges(el); };
    const sm = el.querySelector("#op-small"); if (sm) sm.onclick = () => { F.showSmall = !F.showSmall; renderEdges(el); };
    $$("[data-amin]", el).forEach((b) => b.onclick = () => saveSettings({ arbMin: +b.dataset.amin }).then(() => renderEdges(el)).catch((e) => toast("Could not save: " + e.message)));
    $$("[data-opreal]", el).forEach((b) => b.onclick = () => { const o = OPPS[+b.dataset.opreal]; saveOppCheck(o, "real").then(() => { checked.set(o.key, "real"); toast("Saved: real"); renderEdges(el); }).catch((e) => toast("Couldn't save: " + e.message)); });
    $$("[data-opfake]", el).forEach((b) => b.onclick = () => { const [i, book] = b.dataset.opfake.split("|"), o = OPPS[+i]; saveOppCheck(o, "fake", [book]).then(() => { checked.set(o.key, `${o.legs.find((l) => l.book === book)?.name || book} wasn't there`); toast("Saved"); renderEdges(el); }).catch((e) => toast("Couldn't save: " + e.message)); });
    const at = el.querySelector("#al-test"); if (at) at.onclick = () => testAlert().then(() => toast("Test sent: check your phone")).catch((e) => toast("Couldn't send: " + e.message));
    const ah = el.querySelector("#al-how"); if (ah) ah.onclick = () => { alertsOpen = !alertsOpen; renderEdges(el); };
    const ac = el.querySelector("#al-copy"); if (ac) ac.onclick = () => navigator.clipboard?.writeText(S.alerts.topic).then(() => toast("Topic copied")).catch(() => toast("Select and copy the topic"));
    return;
  }
  // Dec 17 (later): one list on screen at a time. A row of views with counts, one row of dropdown filters, the first 12 cards
  // and a "more" button; the explainers sit in folds under the list. Nothing to scroll past to reach another list.
  const si = steamItems(F.league), md = marketDriven(items);
  const kept = items.filter((e) => !e.muted && !e.avoid), skip = items.filter((e) => !e.muted && e.avoid),
    losing = items.filter((e) => e.muted && !e.policy), ruled = items.filter((e) => e.policy);
  const held = { skip, losing, ruled };
  if (!["best", "moved", "live", "held"].includes(F.view)) F.view = "best";
  if (!held[F.held]) F.held = skip.length ? "skip" : losing.length ? "losing" : "ruled";
  const view = (k, name, n, hot) => `<button class="chip ${F.view === k ? "on" : ""}" data-view="${k}">${name}${n ? ` <span class="pill ${hot ? "pos" : ""}">${n}</span>` : ""}</button>`;
  const sel = (key, vals, name, fmt = (v) => v) => `<label class="ed-sel"><span>${name}</span><select data-fs="${key}">${vals.map((v) => `<option value="${esc(v)}" ${String(F[key]) === String(v) ? "selected" : ""}>${esc(fmt(v))}</option>`).join("")}</select></label>`;
  const more = (list, opacity = 1) => { const n = F.shown || 12; return `<div class="grid tight" style="opacity:${opacity}">${list.slice(0, n).map(edgeCard).join("")}</div>
    ${list.length > n ? `<button class="btn ghost ed-more" id="ed-more">Show ${Math.min(24, list.length - n)} more <span class="tiny muted">· ${list.length - n} left</span></button>` : ""}`; };
  const at = S.steam?.at ? Math.max(0, Math.round((Date.now() - new Date(S.steam.at)) / 60000)) : null;
  const scan = at != null ? ` Last scan ${at <= 0 ? "just now" : `${at} min ago`}.` : "";
  const HELD = {
    skip: ["The record says skip", "Real price gaps, but in a cell that has lost to the close by 2+ standard errors, counted by game (each card says which). Not alerted."],
    losing: ["Losing so far", `These kinds have won less than their fair said by 2+ standard errors over 100+ graded edges (${[...new Set(losing.map((e) => e.muted))].join(", ")}), so they're left out of alerts and picks. They come back on their own if the record turns.`],
    ruled: ["Off by rule", `Kept off the list, alerts and picks by the Nov 20 rules: nothing under 3%; 3-5% only for props the model backs and pick'em lines; no alt lines priced by our model, alternate game lines or one-sided fairs; no taking at Fliff, FanDuel Predicts or ProphetX; NCAAF main game lines only. Added Dec 25: taking at Novig, Kalshi or Polymarket needs 5%, and a pick'em line our model is against is held. Still graded, so the record can bring a rule back. Here now: ${[...new Set(ruled.map((e) => e.muted))].join(", ")}.`],
  };
  let body;
  if (F.view === "moved") {
    body = `${si.length ? `<p class="note">A sharp book just moved and these venues are still at the old price. Windows are minutes: check the app's price, then take it.${scan}</p>${steamList(si)}` : `<div class="td-none" style="margin:6px 0 10px">No sharp move with a venue still behind right now. These come in bursts, and your phone gets an alert when one shows up.${scan}</div>`}
      ${md.length ? `<div class="sec-title">Driven by the market (${md.length})<span class="line"></span></div>${more(md)}${fold("ed-why", "How each reason has done", whyRecord(S.reports?.edgecard, { compact: true }))}` : ""}
      ${fold("ed-mm", "Every line the sharp books have moved today", marketMoves())}`;
  } else if (F.view === "live") {
    body = liveE.length ? `<p class="note">In-play prices that beat the live sharp fair${S.live?.updated ? `, pulled ${Math.max(0, Math.round((Date.now() - new Date(S.live.updated)) / 60000))} min ago` : ""}. Check the app's price before you bet; a logged one grades on the live price 5-30 minutes later.</p>${more(liveE)}`
      : `<div class="empty"><h3>No live edges right now</h3>They show up while a game on the board is in play.</div>`;
  } else if (F.view === "held") {
    const L = held[F.held];
    body = `<div class="bar" style="margin-top:0">${Object.entries(HELD).map(([k, [name]]) => `<button class="chip ${F.held === k ? "on" : ""}" data-held="${k}">${name} <span class="pill">${held[k].length}</span></button>`).join("")}</div>
      ${L.length ? `${more(L, 0.85)}${fold("ed-held-" + F.held, "Why these are held back", `<p class="note" style="margin:0">${esc(HELD[F.held][1])}</p>`)}` : `<div class="empty"><h3>Nothing here</h3>No edges in this group with these filters.</div>`}`;
  } else {
    body = kept.length ? more(kept) : `<div class="empty"><h3>Nothing at this threshold</h3>Lower the minimum edge or check back after the next pull.</div>`;
  }
  const pbc = playbookCard(), P = S.reports?.playbook;
  el.innerHTML = tabs + `<div class="bar ed-views">${view("best", "Best", kept.length)}${view("moved", "Just moved", si.length + md.length, si.length > 0)}${view("live", "Live", liveE.length)}${view("held", "Held back", skip.length + losing.length + ruled.length)}</div>
    <div class="ed-filters">${sel("league", leagues, "League")}${sel("type", ["All", "Lines", "Props", "Pick'em"], "Type")}${sel("venue", venues, "Venue")}${sel("min", [0.015, 0.03, 0.05], "Edge", (m) => `${(m * 100).toFixed(1)}%+`)}${sel("logic", ["All", "Market-driven", "On the playbook", "Model backs it"], "Reason")}</div>
    ${body}
    ${pbc ? fold("ed-pb", `What's working now${P?.lean?.[0] ? `: lean on ${esc(P.lean[0].k.toLowerCase())}` : ""}`, pbc) : ""}
    ${fold("ed-how", "How this list is ranked", `<p class="note" style="margin:0">Prices at your venues that beat the sharp no-vig fair, ranked by edge and by how that kind of edge has actually done, half on its whole record and half on the last few days. Edges in a cell the record says to skip, kinds that keep losing to their fair and the ones a rule turns off are under Held back.</p>`)}`;
  bindTabs(el);
  $$("[data-view]", el).forEach((b) => b.onclick = () => { F.view = b.dataset.view; F.shown = 12; renderEdges(el); });
  $$("[data-held]", el).forEach((b) => b.onclick = () => { F.held = b.dataset.held; F.shown = 12; renderEdges(el); });
  $$("[data-fs]", el).forEach((x) => x.onchange = () => { F[x.dataset.fs] = x.dataset.fs === "min" ? +x.value : x.value; F.shown = 12; renderEdges(el); });
  const mo = el.querySelector("#ed-more"); if (mo) mo.onclick = () => { F.shown = (F.shown || 12) + 24; renderEdges(el); };
  const pb = el.querySelector("#pb-more"); if (pb) pb.onclick = () => { F.pbMore = !F.pbMore; renderEdges(el); };
  bindLog(el);
}
