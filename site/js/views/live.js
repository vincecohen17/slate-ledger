// Live: games in play, our live win chance vs the live market, live edges; per-game live tab.
import { finalCard } from "./final.js";
import { projectedCard } from "../projected.js";
import { S } from "../store.js";
import { esc, am, prob, pct, both, bothP, teamLogo, headshot, ago, bookLogo, edgeBar, $$, odds, oddsTxt } from "../util.js";
import { edgeCard, bindLog, openBtn } from "./common.js";
import { liveRef } from "../fast.js";

const TENNIS = (lg) => lg === "ATP" || lg === "WTA";
export const sitText = (st, league) => {
  if (!st) return "";
  if (TENNIS(league)) return st.detail || `set ${st.set || ""}`;
  if (st.minute != null) return `${st.clock || ""}${st.reds && (st.reds.home || st.reds.away) ? ` · 🟥 ${st.reds.away ? `${st.reds.away} away` : ""}${st.reds.home ? ` ${st.reds.home} home` : ""}` : ""}`;
  if (league === "MLB") return `${st.detail || ""}${st.outs != null && !st.between ? ` · ${st.outs} out` : ""}${st.on1 || st.on2 || st.on3 ? ` · on ${[st.on1 && "1st", st.on2 && "2nd", st.on3 && "3rd"].filter(Boolean).join(", ")}` : ""}`;
  if (league === "NFL" || league === "NCAAF") return `${st.detail || ""}${st.downText ? ` · ${st.downText}` : ""}`;
  return st.detail || `P${st.period} ${st.clock || ""}`;
};

// two stacked bars: our live win chance and the live market's
function wpPair(g, pModel, pMkt) {
  const row = (lab, p, cls) => p == null ? "" : `<div class="lwp"><span class="tiny muted">${lab}</span>
    <div class="lwp-bar ${cls}"><i style="width:${(1 - p) * 100}%"></i><i style="width:${p * 100}%"></i></div>
    <span class="num tiny">${Math.round((1 - p) * 100)}–${Math.round(p * 100)}</span></div>`;
  return row("model", pModel, "md") + row("market", pMkt, "mk");
}

function diamond(st) {
  if (!st || st.on1 == null) return "";
  const b = (on) => `fill="${on ? "var(--accent)" : "var(--panel-3)"}"`;
  return `<svg width="34" height="26" viewBox="0 0 34 26" aria-label="runners"><rect x="13" y="1" width="8" height="8" transform="rotate(45 17 5)" ${b(st.on2)}/>
    <rect x="23" y="11" width="8" height="8" transform="rotate(45 27 15)" ${b(st.on1)}/><rect x="3" y="11" width="8" height="8" transform="rotate(45 7 15)" ${b(st.on3)}/></svg>`;
}

// tennis score: set boxes per player, serving dot
function tennisScore(st, home, away) {
  const pl = st.players || [];
  const row = (name) => {
    const p = pl.find((q) => q.name && name && q.name.toLowerCase().split(" ").pop() === name.toLowerCase().split(" ").pop()) || {};
    return `<span class="row" style="gap:6px"><i class="srv ${p.serving ? "on" : ""}"></i><b>${esc(name)}</b></span>
      <span class="sets">${(p.sets || []).map((g) => `<b class="num">${g}</b>`).join("")}</span>`;
  };
  return `<div class="live-score tennis">${row(away)}${row(home)}</div>`;
}

export function liveCard(x) {
  const st = x.state || {};
  if (TENNIS(x.league)) {
    return `<a class="card live-card" href="#/game/${x.id}/live" style="text-decoration:none;color:inherit">
      <div class="row" style="justify-content:space-between"><span class="pill live">● LIVE</span><span class="tiny muted">${esc(x.league)} · ${esc(sitText(st, x.league))}</span></div>
      ${tennisScore(st, x.home, x.away)}${wpPair(x, x.pHome, x.mkt)}
      <div class="row tiny" style="justify-content:space-between"><span class="muted">${esc(x.home.split(" ").pop())} win chance</span>${x.edges ? `<span class="pill">${x.edges} live edge${x.edges > 1 ? "s" : ""}</span>` : ""}</div></a>`;
  }
  const swing = x.pHome != null && x.mkt != null ? x.pHome - x.mkt : null;
  return `<a class="card live-card" href="#/game/${x.id}/live" style="text-decoration:none;color:inherit">
    <div class="row" style="justify-content:space-between"><span class="pill live">● LIVE</span><span class="tiny muted">${esc(x.league)} · ${esc(sitText(st, x.league))}</span></div>
    <div class="live-score">
      <span class="row">${teamLogo(x.awayRef, x.away, 30)}<b>${esc(x.awayRef?.abbr || x.away)}</b></span><b class="num big">${st.away?.score ?? "–"}</b>
      <span class="row">${teamLogo(x.homeRef, x.home, 30)}<b>${esc(x.homeRef?.abbr || x.home)}</b></span><b class="num big">${st.home?.score ?? "–"}</b>
    </div>${diamond(st)}
    ${wpPair(x, x.pHome, x.mkt)}
    <div class="row tiny" style="justify-content:space-between;margin-top:4px"><span class="muted">home win chance</span>
      ${swing != null && Math.abs(swing) >= 0.04 ? `<span class="pill pos">model ${swing > 0 ? "higher" : "lower"} on ${esc(x.homeRef?.abbr || "home")} by ${Math.round(Math.abs(swing) * 100)}</span>` : ""}
      ${x.edges ? `<span class="pill">${x.edges} live edge${x.edges > 1 ? "s" : ""}</span>` : ""}</div></a>`;
}

// ---------- log a live bet straight off the Live screen
// one spec per side of a live line, named like the ledger (gameId, market, side, the side's own point), at the best live price
const pts = (x) => (x > 0 ? "+" : "") + x;
function lineSpec(g, l, o) {
  const best = l.bestVenue?.[o];
  const short = (t) => t === g.home ? (g.homeRef?.abbr || t) : t === g.away ? (g.awayRef?.abbr || t) : t;
  const label = l.market === "h2h" ? `${o} ML` : l.market === "spreads" ? `${o} ${pts(o === g.home ? l.point : -l.point)}`
    : l.market === "team_totals" ? `${l.team} ${o} ${l.point}` : `${o} ${l.point}`;
  const chip = l.market === "h2h" ? `${short(o)} ML` : l.market === "spreads" ? `${short(o)} ${pts(o === g.home ? l.point : -l.point)}`
    : l.market === "team_totals" ? `${short(l.team)} ${o[0]} ${l.point}` : `${o[0]} ${l.point}`;
  return { chip, best, spec: { label, gameId: g.id, league: g.league, matchup: `${g.away} @ ${g.home}`, commence: g.commence, market: l.market, side: o,
    point: l.market === "spreads" ? (o === g.home ? l.point : -l.point) : l.point ?? null, team: l.team || null,
    am: best?.am ?? null, venue: best?.book, venueName: best?.name, fair: l.fair?.[o] ?? null, source: "live", live: true } };
}
function propSpec(g, r, market, o) {
  const best = r.bestVenue?.[o];
  return { best, spec: { label: `${r.player} ${o} ${r.point} ${market.replace(/^(player|batter|pitcher)_/, "").replace(/_/g, " ")}`, gameId: g.id, league: g.league,
    matchup: `${g.away} @ ${g.home}`, commence: g.commence, market, side: o, point: r.point, player: r.player,
    am: best?.am ?? null, venue: best?.book, venueName: best?.name, fair: r.fair?.[o] ?? null, source: "live", live: true } };
}
const logBtn = ({ chip, best, spec }, cls = "") => `<button class="btn sm ghost lv-q ${cls}" data-log='${esc(JSON.stringify(spec))}' title="${esc(`Log ${spec.label}${best ? ` at ${best.name} ${oddsTxt(best.am)}` : ""}`)}"><b>${esc(chip || spec.label)}</b><span class="tiny muted num">${best ? `${bookLogo(best.book, best.name, 12)} ${esc(oddsTxt(best.am))}` : "type the price"}</span></button>`;
const mainOf = (d, mk, team) => { const ls = (d.lines || []).filter((l) => l.market === mk && l.fair && (!team || l.team === team)); return ls.find((l) => l.isMain) || ls.sort((a, b) => (b.nBooks || 0) - (a.nBooks || 0))[0]; };
const QO = new Set(), QQ = {};       // games with the full log panel open, and each panel's prop search
function propHits(d, q) {
  q = (q || "").trim().toLowerCase();
  const rows = (d.props || []).flatMap((p) => (p.rows || []).filter((r) => r.fair && (!q ? r.isMain : `${r.player} ${p.market.replace(/_/g, " ")}`.toLowerCase().includes(q))).map((r) => ({ r, market: p.market })));
  return rows.sort((a, b) => (b.r.isMain ? 1 : 0) - (a.r.isMain ? 1 : 0)).slice(0, q ? 16 : 6);
}
const propRows = (d, q) => { const h = propHits(d, q);
  return h.length ? h.map(({ r, market }) => `<div class="lv-qp"><span class="small ellip"><b>${esc(r.player)}</b> ${esc(market.replace(/^(player|batter|pitcher)_/, "").replace(/_/g, " "))} ${r.point ?? ""}${r.live?.cur != null ? ` <span class="tiny muted">· ${r.live.cur} now</span>` : ""}</span>
    <span class="lv-qr">${["Over", "Under"].filter((o) => r.fair[o] != null).map((o) => logBtn({ chip: `${o} ${r.point ?? ""}`, ...propSpec(d, r, market, o) })).join("")}</span></div>`).join("")
    : `<div class="tiny muted">${q ? "No live prop matches that." : "No live props priced for this game yet."}</div>`; };
function quickLog(x) {
  const d = S.liveGames.get(x.id);
  const g = { ...x, ...(d || {}) };
  const free = `<button class="btn sm ghost lv-q" data-log='${esc(JSON.stringify({ label: "", gameId: g.id, league: g.league, matchup: `${g.away} @ ${g.home}`, commence: g.commence, source: "live", live: true }))}'>Something else</button>`;
  if (!d || !(d.lines || []).length) return `<div class="lv-quick"><span class="tiny muted">Log a live bet</span><div class="row lv-qr">${free}</div></div>`;
  const ml = mainOf(d, "h2h"), tot = mainOf(d, "totals");
  const quick = [...(ml ? ml.outcomes.filter((o) => o !== "Draw" || ml.outcomes.length === 3).map((o) => lineSpec(g, ml, o)) : []), ...(tot ? tot.outcomes.map((o) => lineSpec(g, tot, o)) : [])];
  const open = QO.has(g.id);
  const more = open ? (() => {
    const sp = mainOf(d, "spreads"), tts = [g.away, g.home].map((t) => mainOf(d, "team_totals", t)).filter(Boolean);
    const others = [...(sp ? sp.outcomes.map((o) => lineSpec(g, sp, o)) : []), ...tts.flatMap((l) => l.outcomes.map((o) => lineSpec(g, l, o)))];
    return `<div class="lv-more">${others.length ? `<div class="row lv-qr">${others.map((q) => logBtn(q)).join("")}</div>` : ""}
      ${(d.props || []).length ? `<input class="lv-qs" data-qs="${esc(g.id)}" placeholder="Find a player prop" value="${esc(QQ[g.id] || "")}"><div class="col lv-qh" data-qh="${esc(g.id)}" style="gap:2px">${propRows(d, QQ[g.id])}</div>` : ""}
      <div class="row lv-qr">${free}<a class="btn sm ghost" href="#/game/${esc(g.id)}/live">Whole game</a></div></div>`; })() : "";
  return `<div class="lv-quick"><span class="tiny muted">Log a live bet <span class="muted">· best price at your venues now</span></span>
    <div class="row lv-qr">${quick.map((q) => logBtn(q)).join("")}<button class="btn sm ghost" data-qo="${esc(g.id)}">${open ? "Less" : "More"}</button></div>${more}</div>`;
}

export function renderLive(el) {
  const L = S.live;
  const games = L?.games || [];
  const edges = (L?.edges || []).filter((e) => e.edge >= 0.015);
  el.innerHTML = `<div class="row" style="justify-content:space-between;margin-top:14px;flex-wrap:wrap;gap:8px"><h2 style="margin:0">Live</h2>
      <span class="tiny muted">${L?.updated ? `live prices ${ago(L.updated)} · refreshes every minute while this screen is open · ${L.creditsToday ?? 0} live credits today` : "waiting for the first live pull"}</span></div>
    <p class="note">Live prices move in seconds and our feed is about a minute behind, so treat every live edge as a lead: open the app, check the price is still there, then decide.</p>
    ${(() => { const open = [...S.bets.values()].filter((b) => b.status === "pending" && b.commence && Date.now() - new Date(b.commence) > -3600000);
      return open.length ? projectedCard({ items: open, title: "Your open bets right now" }) : ""; })()}
    ${games.length ? `<div class="grid">${games.map((x) => `<div class="col lv-cell">${liveCard(x)}${quickLog(x)}</div>`).join("")}</div>` : `<div class="empty"><h3>No games in play</h3>Games show up here once they start.</div>`}
    ${(() => { const fin = (S.finals || []).filter((x) => Date.now() - new Date(x.commence) < 10 * 3600000 && (!x.tennis || x.gameId)).slice(0, 12);
      return fin.length ? `<div class="sec-title">Just finished<span class="line"></span></div><div class="grid tight">${fin.map(finalCard).join("")}</div>` : ""; })()}
    <div class="sec-title">Live edges<span class="line"></span></div>
    ${edges.length ? `<div class="grid tight">${edges.slice(0, 60).map(edgeCard).join("")}</div>` : `<div class="card note">Nothing beats the live fair right now.</div>`}`;
  bindLog(el);
  $$("[data-qo]", el).forEach((b) => b.onclick = () => { const id = b.dataset.qo; QO.has(id) ? QO.delete(id) : QO.add(id); renderLive(el); });
  $$("[data-qs]", el).forEach((i) => i.oninput = () => {          // search updates only its results, so typing keeps focus
    const id = i.dataset.qs; QQ[id] = i.value;
    const box = el.querySelector(`[data-qh="${CSS.escape(id)}"]`), d = S.liveGames.get(id);
    if (box && d) { box.innerHTML = propRows({ ...d, id }, i.value); bindLog(box); }
  });
}

// game page Live tab
export function renderGameLive(el, g) {
  const d = S.liveGames.get(g.id);
  if (!d) { el.insertAdjacentHTML("beforeend", `<div class="card note">Waiting for the first live pull for this game (about a minute).</div>`); return; }
  const st = d.state || {}, m = d.model || {};
  const lines = (d.lines || []).filter((l) => ["h2h", "spreads", "totals", "team_totals"].includes(l.market) && l.fair);
  const row = (l, o) => {
    const best = l.bestVenue?.[o];
    const fair = l.fair?.[o], md = l.model?.[o];
    const ref = liveRef(l, o, d.links || g.links);          // the best venue's slip (or its game page) for this live price
    const lab = l.market === "h2h" ? `${o} ML` : l.market === "spreads" ? `${o} ${o === g.home ? (l.point > 0 ? "+" : "") + l.point : (-l.point > 0 ? "+" : "") + -l.point}`
      : l.market === "team_totals" ? `${l.team} ${o} ${l.point}` : `${o} ${l.point}`;
    const own = l.market === "spreads" ? (o === g.home ? l.point : -l.point) : l.point ?? null;
    const lg = { label: lab, gameId: g.id, league: g.league, matchup: `${g.away} @ ${g.home}`, commence: g.commence, market: l.market, side: o, point: own,
      team: l.team || null, am: best?.am ?? null, venue: best?.book, venueName: best?.name, fair: fair ?? null, source: "live", live: true };
    return `<div class="lv-row"><span class="ellip">${esc(lab)}</span>
      <span class="num">${best ? `${bookLogo(best.book, best.name, 13)} ${odds(best.am)}` : "–"}</span>
      <span class="num tiny">${fair != null ? bothP(fair) : "–"}</span>
      <span class="num tiny ${md != null && fair != null ? (md - fair >= 0.03 ? "pos" : md - fair <= -0.03 ? "neg" : "") : ""}">${md != null ? prob(md) : "–"}</span>
      ${edgeBar(best?.edge, 0.08)}<span class="row lv-act" style="gap:4px;justify-content:flex-end">${ref ? openBtn(ref, 0) : ""}<button class="btn sm ghost lv-log" data-log='${esc(JSON.stringify(lg))}' title="log a live bet on this">Log</button></span></div>`;
  };
  // one line per market: the main one (most books, closest to a coin flip), team totals for both teams
  const pick = (mk) => { const ls = lines.filter((l) => l.market === mk); return ls.find((l) => l.isMain) || ls.sort((a, b) => (b.nBooks || 0) - (a.nBooks || 0))[0]; };
  const tts = [g.home, g.away].map((t) => lines.filter((l) => l.market === "team_totals" && l.team === t).sort((a, b) => (b.nBooks || 0) - (a.nBooks || 0))[0]);
  const mainLines = [pick("h2h"), pick("spreads"), pick("totals"), ...tts].filter(Boolean);
  const props = (d.props || []).flatMap((p) => p.rows.filter((r) => r.live && r.isMain).map((r) => ({ ...r, market: p.market })))
    .sort((a, b) => Math.abs((b.live.Over ?? 0.5) - (b.fair?.Over ?? 0.5)) - Math.abs((a.live.Over ?? 0.5) - (a.fair?.Over ?? 0.5))).slice(0, 24);
  el.insertAdjacentHTML("beforeend", `<div class="col" style="gap:12px">
    <div class="card"><div class="row" style="justify-content:space-between;flex-wrap:wrap"><span class="pill live">● LIVE</span><span class="tiny muted">${esc(sitText(st, d.league))} · prices ${ago(d.updated)}</span></div>
      ${TENNIS(d.league) ? tennisScore(st, g.home, g.away) : `<div class="live-score big2">
        <span class="row">${teamLogo(g.awayRef, g.away, 40)}<b>${esc(g.away)}</b></span><b class="num">${st.away?.score ?? "–"}</b>
        <span class="row">${teamLogo(g.homeRef, g.home, 40)}<b>${esc(g.home)}</b></span><b class="num">${st.home?.score ?? "–"}</b></div>`}${diamond(st)}
      ${wpPair(g, m.pHome, (d.lines.find((l) => l.market === "h2h")?.fair || {})[g.home])}
      <div class="row tiny muted" style="gap:14px;flex-wrap:wrap;margin-top:6px">
        ${m.margin != null ? `<span>model final margin ${g.homeRef?.abbr || "home"} ${m.margin > 0 ? "+" : ""}${(+m.margin).toFixed(1)}</span>` : ""}
        ${m.total != null ? `<span>model final total ${(+m.total).toFixed(1)}</span>` : ""}
        ${m.left != null ? `<span>${Math.round(m.left * 100)}% of the game left</span>` : ""}
        ${m.pDraw != null ? `<span>draw ${prob(m.pDraw)}</span>` : ""}
        ${m.serve ? `<span>points won on serve (model): ${esc(g.home.split(" ").pop())} ${Math.round(m.serve[0] * 100)}%, ${esc(g.away.split(" ").pop())} ${Math.round(m.serve[1] * 100)}%</span>` : ""}</div></div>
    <div class="card"><b>Live lines</b> <span class="tiny muted">best price at your venues · live fair · our live model · edge</span>
      <div class="lv-head tiny muted"><span>Bet</span><span>Best</span><span>Fair</span><span>Model</span><span>Edge</span><span></span></div>
      ${mainLines.map((l) => l.outcomes.map((o) => row(l, o)).join("")).join("") || `<div class="note">No live lines yet.</div>`}</div>
    ${props.length ? `<div class="card"><b>Live props</b> <span class="tiny muted">now → our projected final · chance over the line (model vs market)</span>
      ${props.map((r) => `<div class="lv-prop">${headshot({ player: r.player, headshot: r.headshot }, 30)}
        <span class="col" style="gap:0;min-width:0"><span class="small ellip"><b>${esc(r.player)}</b> ${esc(r.market.replace(/^player_/, "").replace(/_/g, " "))} ${r.point}</span>
          <span class="tiny muted"><b class="num">${r.live.cur}</b> now → <b class="num">${r.live.proj}</b> projected</span></span>
        <div class="lv-prog"><i style="width:${Math.min(100, r.live.cur / Math.max(r.point, 0.5) * 100)}%"></i><i class="ln" style="left:${Math.min(100, r.point / Math.max(r.point, r.live.proj, 0.5) * 100)}%"></i></div>
        <span class="num tiny ${r.live.Over - (r.fair?.Over ?? 0.5) >= 0.05 ? "pos" : r.live.Over - (r.fair?.Over ?? 0.5) <= -0.05 ? "neg" : ""}">O ${prob(r.live.Over)}<br><span class="muted">mkt ${prob(r.fair?.Over)}</span></span>
        <span class="col" style="gap:3px">${["Over", "Under"].map((o) => `<span class="row" style="gap:3px;flex-wrap:nowrap"><button class="btn sm ghost lv-log" data-log='${esc(JSON.stringify({ label: `${r.player} ${o} ${r.point} ${r.market.replace(/^(player|batter|pitcher)_/, "").replace(/_/g, " ")}`,
          gameId: g.id, league: g.league, matchup: `${g.away} @ ${g.home}`, commence: g.commence, market: r.market, side: o, point: r.point, player: r.player,
          am: r.bestVenue?.[o]?.am ?? null, venue: r.bestVenue?.[o]?.book, venueName: r.bestVenue?.[o]?.name, fair: r.fair?.[o] ?? null, source: "live", live: true }))}'>${o[0]}</button>${(() => { const ref = liveRef(r, o, d.links || g.links); return ref ? openBtn(ref, 0, true) : ""; })()}</span>`).join("")}</span></div>`).join("")}</div>` : ""}
    ${d.edges?.length ? `<div class="sec-title">Live edges in this game<span class="line"></span></div><div class="grid tight">${d.edges.map(edgeCard).join("")}</div>` : ""}</div>`);
  bindLog(el);
}
