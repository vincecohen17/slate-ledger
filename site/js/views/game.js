import { S, loadProps, propsFor } from "../store.js";
import { esc, am, pct, prob, fmtTime, fmtDay, teamLogo, headshot, leagueLogo, wpBar, signPt, mktName, edgeCls, bindTips, spark, hitRate, both, marketInfo, bookLogo, $$, oddsP, oddsTxtP } from "../util.js";
import { edgeCard, ladder, bindLog, labBtn, logSheet } from "./common.js";
import { pickCard } from "./picks.js";
import { renderMatchup } from "./matchup.js";
import { renderGameLive } from "./live.js";
import { marketTab } from "./market.js";
import { gameTracker, betLegs } from "../projected.js";

const open = new Set();
let propMarket = null;

function hero(g) {
  const ml = g.lines.find((l) => l.market === "h2h");
  const sp = g.lines.find((l) => l.market === "spreads" && l.isMain);
  const tot = g.lines.find((l) => l.market === "totals" && l.isMain);
  const cA = g.awayRef?.color || "transparent", cH = g.homeRef?.color || "transparent";
  const nEdges = S.edges.filter((e) => e.gameId === g.id).length;
  return `<div class="hero"><div class="glow" style="background:linear-gradient(90deg, ${esc(cA)} 0%, transparent 45%, transparent 55%, ${esc(cH)} 100%)"></div>
    <div class="hero-meta">${leagueLogo(g.leagueLogo, g.league, 16)}<b>${esc(g.league)}</b>·<span>${fmtDay(g.commence)} · ${fmtTime(g.commence)} PT</span></div>
    <div class="teams">
      <div class="team">${teamLogo(g.awayRef, g.away, 76)}<span class="nm">${esc(g.away)}</span></div>
      <div class="vs">@</div>
      <div class="team">${teamLogo(g.homeRef, g.home, 76)}<span class="nm">${esc(g.home)}</span></div>
    </div>
    ${ml?.fair ? wpBar(g.away, g.home, ml.fair[g.away], ml.fair[g.home], g.awayRef, g.homeRef) : ""}
    <div class="fair-chips">
      ${ml?.fair ? `<div class="fc"><div class="k">Fair moneyline</div><div class="v row" style="gap:10px">${oddsP(ml.fair[g.away])}<span class="faint">/</span>${oddsP(ml.fair[g.home])}</div><div class="s">${esc(g.awayRef?.abbr || "away")} / ${esc(g.homeRef?.abbr || "home")}</div></div>` : ""}
      ${sp?.fair ? `<div class="fc"><div class="k">Spread</div><div class="v">${esc(g.homeRef?.abbr || "")} ${signPt(sp.point)}</div><div class="s">fair ${oddsTxtP(sp.fair[g.home])} / ${oddsTxtP(sp.fair[g.away])}</div></div>` : ""}
      ${tot?.fair ? `<div class="fc"><div class="k">Total</div><div class="v">${tot.point}</div><div class="s">over ${prob(tot.fair.Over)} · under ${prob(tot.fair.Under)}</div></div>` : ""}
      <div class="fc"><div class="k">Edges</div><div class="v ${nEdges ? "pos" : ""}">${nEdges}</div><div class="s">at your venues</div></div>
    </div></div>`;
}

function sidesBlock(g, l, limit, all) {
  const k = marketInfo(l.market).kind;
  const lab = (o) => k === "spreads" ? `${o} ${signPt(o === g.home ? l.point : -l.point)}` : k === "team_totals" ? `${l.team} ${o} ${l.point}` : k === "totals" ? `${o} ${l.point}` : o;
  const ref = (o) => o === g.home ? g.homeRef : o === g.away ? g.awayRef : null;
  const own = (o) => (l.point == null ? null : k === "spreads" && o !== g.home ? -l.point : l.point);
  const started = new Date(g.commence) <= new Date(), live = !!g.liveLines;
  const info = marketInfo(l.market), per = info.period ? `${info.period} ` : "";
  // the bet this side names; Log opens the sheet at the best price at your venues, a venue row logs at that venue's price
  const spec = (o) => ({ label: `${per}${k === "h2h" ? `${o} ML` : lab(o)}`, gameId: g.id, league: g.league, matchup: `${g.away} @ ${g.home}`, commence: g.commence,
    market: l.market, side: o, point: own(o), team: l.team || null, ...(started ? { source: "live", live: true } : {}) });
  const logB = (o) => { const b = l.bestVenue?.[o];
    return `<button class="btn sm ${started ? "" : "ghost"}" data-log='${esc(JSON.stringify({ ...spec(o), am: b?.am ?? null, venue: b?.book, venueName: b?.name, fair: l.fair?.[o] ?? null }))}' title="log this bet${b ? ` at ${esc(b.name)}` : ""}">${started ? "Log live" : "Log"}</button>`; };
  return `<div class="sides">${l.outcomes.map((o) => `<div><div class="side-h">${ref(o) || o === g.home || o === g.away ? teamLogo(ref(o), o, 22) : ""}<span>${esc(lab(o))}</span><span class="spacer"></span>${logB(o)}${!started && l.fair ? labBtn({ gameId: g.id, market: l.market, side: o, point: own(o), team: l.team || null }, { venue: l.bestVenue?.[o]?.book }) : ""}</div>${ladder(l, o, limit, all, spec(o))}</div>`).join("")}</div>${started && !live ? `<div class="tiny muted">Pre-game prices (no live pull for this game yet): type the price you're getting.</div>` : ""}`;
}

function overview(g) {
  const edges = S.edges.filter((e) => e.gameId === g.id).slice(0, 6);
  let h = `<div class="sec-title">Best bets at your venues<span class="line"></span></div>`;
  h += edges.length ? `<div class="grid tight">${edges.map(edgeCard).join("")}</div>`
    : `<div class="card muted">No price at your venues beats the sharp fair right now. Check the props tab or come back closer to start.</div>`;
  for (const [m, t] of [["h2h", "Moneyline"], ["spreads", "Spread"], ["totals", "Total"]]) {
    const l = g.lines.find((x) => x.market === m && x.isMain);
    if (!l) continue;
    h += `<div class="sec-title">${t}${m !== "h2h" ? ` · main line` : ""}<span class="line"></span><span class="tiny">${l.nBooks} books</span></div>${sidesBlock(g, l, 5, false)}`;
  }
  return h;
}

// log any line, listed or not: type, side and number -> a bet named like the ledger (market, side, own point), so it
// grades from the final score; a matching listed line fills in the best price and the fair
const ANY = { kind: "spreads", side: null, pt: "", per: "" };
function anyLine(g) {
  const started = new Date(g.commence) <= new Date();
  const sides = ANY.kind === "totals" ? ["Over", "Under"] : ANY.kind === "team_totals" ? [`${g.away} Over`, `${g.away} Under`, `${g.home} Over`, `${g.home} Under`] : [g.away, g.home];
  if (!sides.includes(ANY.side)) ANY.side = sides[0];
  return `<div class="card any-line"><div class="row" style="justify-content:space-between;gap:6px;flex-wrap:wrap"><b>Log any line</b>
      <span class="tiny muted">${started ? "live bet · " : ""}any number, listed here or not</span></div>
    <div class="any-row">
      <select id="al-kind">${[["h2h", "Moneyline"], ["spreads", "Spread"], ["totals", "Total"], ["team_totals", "Team total"]].map(([k, t]) => `<option value="${k}" ${k === ANY.kind ? "selected" : ""}>${t}</option>`).join("")}</select>
      <select id="al-per">${[["", "Full game"], ["_h1", "1st half"], ["_q1", "1st quarter / period"]].map(([k, t]) => `<option value="${k}" ${k === ANY.per ? "selected" : ""}>${t}</option>`).join("")}</select>
      <select id="al-side">${sides.map((x) => `<option ${x === ANY.side ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>
      ${ANY.kind === "h2h" ? "" : `<input id="al-pt" inputmode="decimal" placeholder="${ANY.kind === "spreads" ? "-6.5" : "44.5"}" value="${esc(ANY.pt)}">`}
      <button class="btn sm" id="al-go">${started ? "Log live" : "Log"}</button></div></div>`;
}
function anyLineSpec(g) {
  const k = ANY.kind, per = ANY.per, started = new Date(g.commence) <= new Date();
  const pt = k === "h2h" ? null : parseFloat(String(ANY.pt).replace(/[^0-9.+-]/g, ""));
  if (k !== "h2h" && !Number.isFinite(pt)) return null;
  let side = ANY.side, team = null;
  if (k === "team_totals") { team = side.replace(/ (Over|Under)$/, ""); side = side.endsWith("Over") ? "Over" : "Under"; }
  // the listed line with this number, if any (main or alternate), for the price and the fair
  const want = (l) => { const b = l.market.replace("alternate_", "");
    if (b !== k + per || (team && l.team !== team)) return false;
    if (k === "h2h") return true;
    const own = k === "spreads" ? (side === g.home ? l.point : -l.point) : l.point;
    return Math.abs(own - pt) < 1e-6; };
  const l = (g.lines || []).find(want);
  const main = (g.lines || []).find((x) => x.market === k + per && x.isMain && (!team || x.team === team));
  const mainOwn = main && k !== "h2h" ? (k === "spreads" ? (side === g.home ? main.point : -main.point) : main.point) : null;
  const market = l ? l.market : k === "h2h" || mainOwn == null || Math.abs(mainOwn - pt) < 1e-6 ? k + per : `alternate_${k}${per}`;
  const pl = per === "_h1" ? "1H " : per === "_q1" ? "1Q " : "";
  const label = k === "h2h" ? `${pl}${side} ML` : k === "spreads" ? `${pl}${side} ${signPt(pt)}` : k === "totals" ? `${pl}${side} ${pt}` : `${pl}${team} ${side} ${pt}`;
  const b = l?.bestVenue?.[side];
  return { label, gameId: g.id, league: g.league, matchup: `${g.away} @ ${g.home}`, commence: g.commence, market, side, point: pt, team,
    am: b?.am ?? null, venue: b?.book, venueName: b?.name, fair: l?.fair?.[side] ?? null, ...(started ? { source: "live", live: true } : { source: "manual-line" }) };
}
export function bindAnyLine(el, g, rerender) {
  const k = el.querySelector("#al-kind"); if (!k) return;
  k.onchange = () => { ANY.kind = k.value; ANY.side = null; rerender(); };
  el.querySelector("#al-per").onchange = (e) => { ANY.per = e.target.value; };
  el.querySelector("#al-side").onchange = (e) => { ANY.side = e.target.value; };
  const pi = el.querySelector("#al-pt"); if (pi) pi.oninput = () => { ANY.pt = pi.value; };
  el.querySelector("#al-go").onclick = () => { const sp = anyLineSpec(g); if (!sp) { pi?.focus(); pi?.classList.add("bad"); return; } logSheet(sp); };
}

function lines(g) {
  // group: main markets first, then each period, alternates collapsed behind a button
  const groups = new Map();
  for (const l of g.lines) {
    const info = marketInfo(l.market);
    const key = info.period + "|" + info.kind + (l.team ? "|" + l.team : "");
    if (!groups.has(key)) groups.set(key, { info, team: l.team, lines: [] });
    groups.get(key).lines.push(l);
  }
  const rank = (x) => (x.info.period ? 10 : 0) + ({ h2h: 0, spreads: 1, totals: 2, team_totals: 3, other: 4 }[x.info.kind] ?? 5);
  const out = [];
  for (const grp of [...groups.values()].sort((a, b) => rank(a) - rank(b))) {
    const ls = grp.lines.sort((a, b) => (b.isMain ? 1 : 0) - (a.isMain ? 1 : 0) || (a.point ?? 0) - (b.point ?? 0));
    const key = g.id + "|" + grp.info.period + grp.info.kind + (grp.team || "");
    const showAll = open.has(key);
    const main = ls.filter((l) => l.isMain || (!grp.info.alt && ls.length === 1));
    const shown = showAll ? ls : (main.length ? main : ls.slice(0, 1));
    for (const l of shown) {
      const info = marketInfo(l.market);
      const t = `${info.label}${l.team ? " · " + esc(l.team) : ""}${info.kind === "spreads" ? ` · ${esc(g.homeRef?.abbr || g.home)} ${signPt(l.point)}` : info.kind === "totals" || info.kind === "team_totals" ? ` ${l.point}` : ""}`;
      const bk = g.id + l.id, all = open.has(bk);
      out.push(`<div class="panel"><h3><span>${t} ${l.isMain && info.kind !== "h2h" ? `<span class="pill s">main</span>` : ""}</span>
        <span class="row"><span class="tiny muted">fair from ${esc(l.fairSource || "–")}</span><button class="btn sm ghost" data-all="${esc(bk)}">${all ? "Key books" : `All ${l.nBooks} books`}</button></span></h3>
        <div class="pad">${sidesBlock(g, l, 7, all)}</div></div>`);
    }
    if (ls.length > shown.length || showAll && ls.length > 1) {
      out.push(`<button class="btn sm ghost" style="margin:-4px 0 10px" data-all="${esc(key)}">${showAll ? "Hide" : "Show"} ${ls.length - (showAll ? 1 : shown.length)} more ${esc(grp.info.label.toLowerCase())} lines</button>`);
    }
  }
  return out.join("");
}

function propCard(player, rows, market, gid) {
  rows.sort((a, b) => (b.isMain ? 1 : 0) - (a.isMain ? 1 : 0) || a.point - b.point);
  const main = rows[0];
  const info = [main.team, main.pos].filter(Boolean).join(" · ");
  // main line, any pick'em line, and the single best-priced alt line inside a sensible range
  const inRange = (r) => r.fair?.Over == null || (r.fair.Over > 0.15 && r.fair.Over < 0.85);
  const bestAlt = rows.filter((r) => !r.isMain && !(r.dfs || []).length && inRange(r))
    .map((r) => ({ r, e: Math.max(r.bestVenue?.Over?.edge ?? -1, r.bestVenue?.Under?.edge ?? -1) }))
    .filter((x) => x.e > 0.005).sort((a, b) => b.e - a.e)[0]?.r;
  const shown = rows.filter((r) => r.isMain || (r.dfs || []).length || r === bestAlt).slice(0, 4);
  const lineHtml = (r) => {
    const f = r.fair || {};
    const po = f.Over ?? f.Yes, pu = f.Under ?? f.No;
    const bo = r.bestVenue?.Over || r.bestVenue?.Yes, bu = r.bestVenue?.Under || r.bestVenue?.No;
    const gd = (r.dfs || []).filter((d) => d.alt === "goblin" || d.alt === "demon").map((d) => `<span class="pill ${d.alt === "goblin" ? "gob" : "dem"}" title="${esc(d.name)} ${d.alt} ${d.point}: Over only, pays ${d.alt === "goblin" ? "less" : "more"} than a standard pick. Our chance it goes over: ${prob(d.pOver, 1)}. Worth it if the app's multiplier is at least ${(d.minMult?.Over ?? 0).toFixed(2)}x.">${bookLogo(d.book, d.name, 13)} ${d.alt === "goblin" ? "🟢 goblin" : "😈 demon"} O ${prob(d.pOver)}${d.minMult?.Over ? ` <span class="muted">≥${d.minMult.Over.toFixed(2)}x</span>` : ""}</span>`).join(" ");
    // pick'em: judged sides, plus the smallest multiplier worth taking on apps whose payouts are not in the feed
    const pk = (r.dfs || []).filter((d) => d.side || (d.minMult && !d.alt)).map((d) => {
      const mm = d.minMult || {};
      const sides = Object.entries(mm).map(([s_, m]) => `${s_[0]} ≥${m.toFixed(2)}x`).join(" · ");
      const t = d.flex || Object.keys(mm).length ? `${d.name} line ${d.point}: our over chance ${prob(d.fairOver, 1)}. Worth it if the app pays at least ${sides || "1x"} (1x = a standard pick).`
        : `${d.name} line ${d.point}: our ${d.side} chance ${prob(d.p)} vs ${prob(d.be ?? 0.5774, 1)} to break even at this line's payout`;
      return `<span class="pill ${d.edge >= 0.02 ? "pos" : ""}" title="${esc(t)}">${bookLogo(d.book, d.name, 13)} ${esc(d.name)} ${d.side ? `${d.side[0]} ${prob(d.p)}` : ""}${sides ? ` <span class="muted">${sides}</span>` : ""}</span>`;
    }).join(" ");
    return `<div class="pl">
      <div class="pl-h"><b class="num">${r.point ?? ""}</b><span class="tiny muted">${r.isMain ? "main line" : r.modelFair ? "alt · market model" : "alt"}</span></div>
      ${r.model?.Over != null ? `<div class="row tiny" style="gap:6px;margin-top:4px"><span class="pill ${r.model.Over - (po ?? 0.5) >= 0.04 ? "pos" : r.model.Over - (po ?? 0.5) <= -0.04 ? "neg" : ""}">our model ${r.model.mean} · O ${prob(r.model.Over)}</span></div>` : ""}
      ${po != null && pu != null ? `<div class="ou"><i style="width:${po * 100}%"></i><i style="width:${pu * 100}%"></i></div>
      <div class="pl-b tiny muted"><span>Over ${prob(po)}</span><span>Under ${prob(pu)}</span></div>` : po != null ? `<div class="tiny muted">Yes ${prob(po)}</div>` : ""}
      <div class="pl-b" style="margin-top:4px">
        <span class="mini ${edgeCls(bo?.edge)}">O ${bo ? `${both(bo.am)} <span class="tiny">${bookLogo(bo.book, bo.name, 13)} ${esc(bo.name)} ${pct(bo.edge)}</span>` : "–"}${gid && po != null ? labBtn({ gameId: gid, market, side: f.Over != null ? "Over" : "Yes", point: r.point, player }, { venue: bo?.book }, "+") : ""}</span>
        <span class="mini ${edgeCls(bu?.edge)}">U ${bu ? `${both(bu.am)} <span class="tiny">${bookLogo(bu.book, bu.name, 13)} ${esc(bu.name)} ${pct(bu.edge)}</span>` : "–"}${gid && pu != null ? labBtn({ gameId: gid, market, side: f.Under != null ? "Under" : "No", point: r.point, player }, { venue: bu?.book }, "+") : ""}</span>
      </div>
      ${r.last10?.length ? `<div class="l10" style="margin-top:6px">${spark(r.last10, r.point)}<span>last ${r.last10.length}: ${hitRate(r.last10, r.point)} · avg ${(r.last10.reduce((a, b) => a + b, 0) / r.last10.length).toFixed(1)}</span></div>` : ""}${pk || gd ? `<div class="row" style="flex-wrap:wrap;gap:4px;margin-top:6px">${pk}${gd}</div>` : ""}</div>`;
  };
  return `<div class="card pc"><div class="pc-top">${headshot(main, 54)}<div class="col"><b>${esc(player)}</b><span class="tiny muted">${esc(info || mktName(market))}</span></div></div>
    <div class="pc-lines">${shown.map(lineHtml).join("")}</div></div>`;
}

function props(g) {
  const docs = propsFor(g.id);
  if (!docs.length) return `<div class="empty"><h3>No props for this game yet</h3>Props are pulled for games starting within about a day.</div>`;
  const markets = docs.map((d) => d.market).sort();
  if (!propMarket || !markets.includes(propMarket)) propMarket = markets.includes("player_points") ? "player_points" : markets[0];
  const d = docs.find((x) => x.market === propMarket);
  const byP = new Map();
  d.rows.forEach((r) => { if (!byP.has(r.player)) byP.set(r.player, []); byP.get(r.player).push(r); });
  const score = (rows) => Math.max(...rows.flatMap((r) => [r.bestVenue?.Over?.edge ?? -1, r.bestVenue?.Under?.edge ?? -1, ...(r.dfs || []).map((x) => x.edge ?? -1)]));
  const players = [...byP.entries()].sort((a, b) => score(b[1]) - score(a[1]));
  return `<div class="bar">${markets.map((m) => `<button class="chip ${m === propMarket ? "on" : ""}" data-pm="${m}">${esc(mktName(m))}</button>`).join("")}
    <span class="spacer"></span><span class="tiny muted">Gold = chance of the over at the sharp fair</span></div>
    <div class="grid tight">${players.map(([p, rows]) => propCard(p, rows, propMarket, g.id)).join("")}</div>`;
}

// My bets (Dec 25): the open bets with a pick in this game, followed pick by pick (projected.js gameTracker)
function myBets(id) {
  const pend = [...S.bets.values()].filter((b) => b.status === "pending"), legs = pend.map((b) => betLegs(b));
  const mine = legs.filter((ls) => ls.some((l) => l.gameId === id));
  for (const ls of mine) for (const l of ls) if (l.player && l.gameId) loadProps(l.gameId);      // prop rows the projection reads, other games' legs too
  return { n: new Set(mine.flatMap((ls) => ls.filter((l) => l.gameId === id).map((l) => [l.market, l.side, l.point, l.player, l.team].join("|")))).size,
    html: () => gameTracker({ items: pend, gameId: id }) };
}

export function renderGame(el, id, tab) {
  const g = S.games.get(id), mb = myBets(id);
  if (!g && tab === "bets" && mb.n) {      // a bet's game that is not on the board (no odds feed): the tracker alone
    const d = S.liveGames.get(id);
    el.innerHTML = `<a class="back" href="#/ledger/bets">← Open bets</a><h2 style="margin:10px 0">${esc(d?.away && d?.home ? `${d.away} @ ${d.home}` : "Your picks in this game")}</h2>${mb.html()}`;
    return;
  }
  const isLive = (S.liveGames.has(id) && !S.liveGames.get(id).final) || (g && new Date(g.commence) < new Date() && Date.now() - new Date(g.commence) < 5 * 3600000);
  tab = tab || (isLive ? "live" : "matchup");
  if (!g) { el.innerHTML = `<div class="empty"><h3>Game not on the board</h3><a href="#/board">Back to the board</a></div>`; return; }
  loadProps(id);
  const picks = [...S.picks.values()].filter((p) => p.gameId === id);
  const tabs = [...(isLive ? [["live", "● Live"]] : []), ...(mb.n ? [["bets", "My bets"]] : []), ["matchup", "Matchup"], ["overview", "Best bets"], ["lines", "Lines"], ["market", "Market"], ["props", "Props"], ...(picks.length ? [["pick", `Pick${picks.length > 1 ? "s" : ""}`]] : [])];
  let h = `<a class="back" href="#/board">← Board</a>${hero(g)}
    <div class="bar">${tabs.map(([k, t]) => `<a class="chip ${k === tab ? "on" : ""}" href="#/game/${id}/${k}">${t}</a>`).join("")}
    <span class="spacer"></span><span class="tiny muted">Bars: edge vs sharp fair · <span class="pos">teal</span> = value, <span class="neg">orange</span> = overpriced</span></div>`;
  const lv = S.liveGames.get(id), gl = lv && !lv.final && (lv.lines || []).length ? { ...g, lines: lv.lines, liveLines: true } : g;
  if (gl.liveLines && (tab === "lines" || tab === "overview")) h += `<div class="card note" style="margin:8px 0"><span class="pill live">● LIVE</span> In-play prices${lv.updated ? `, pulled ${Math.max(0, Math.round((Date.now() - new Date(lv.updated)) / 60000))} min ago` : ""}. Tap Log live (best price) or any venue's row to log at that price; check the app first, live prices move fast.</div>`;
  if (tab === "lines") h += anyLine(gl) + lines(gl);
  else if (tab === "props") h += props(g);
  else if (tab === "pick") h += `<div class="grid">${picks.map(pickCard).join("")}</div>`;
  else if (tab === "overview") h += overview(gl);
  else if (tab === "market") h += marketTab(g);
  else if (tab === "bets") h += mb.html() || `<div class="card muted">No open bet has a pick in this game. <a href="#/ledger/bets">All open bets</a></div>`;
  el.innerHTML = h;
  if (tab === "matchup") renderMatchup(el, g);
  if (tab === "live") renderGameLive(el, g);
  $$("[data-all]", el).forEach((b) => b.onclick = () => { open.has(b.dataset.all) ? open.delete(b.dataset.all) : open.add(b.dataset.all); renderGame(el, id, tab); });
  $$("[data-pm]", el).forEach((b) => b.onclick = () => { propMarket = b.dataset.pm; renderGame(el, id, tab); });
  if (tab === "lines") bindAnyLine(el, gl, () => renderGame(el, id, tab));
  bindLog(el); bindTips(el);
}
