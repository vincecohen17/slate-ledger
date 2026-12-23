import { slipLink, fastKey } from "../fast.js";
import { whyBlock } from "./market.js";
import { S, loadAllProps, saveBet, savePromo } from "../store.js";
import { esc, am, pct, prob, fmtTime, teamLogo, headshot, edgeBar, bookPill, sheet, toast, uid, decFromAm, amFromProb, todayPT, both, bothP, spark, hitRate, bookTag, bookLogo, kellyStake, centsTag, oddsFromInput, PRED, kUsd, $, $$, odds as odds3, oddsP, oddsTxt, oddsTxtP } from "../util.js";
import { VENUES } from "../lab.js";
import { settleProfit, isBoost, promoOpen, singleUse, legs as boardLegs } from "../promo.js";
import { money } from "../util.js";
import { addToLab } from "./lab.js";

// categories for bets with no game on our board (prediction markets and the like); saved as the bet's league
export const NONSPORT = ["Politics", "Economics", "Culture", "Weather", "Other"];

// image for a bet: player headshot for props, team logo for team sides, league logo otherwise
export function betImage(item, size = 42) {
  if (item.headshot || item.player) return headshot({ player: item.player || item.label, headshot: item.headshot }, size);
  const g = S.games.get(item.gameId);
  if (g && item.label) {
    if (item.label.startsWith(g.home)) return teamLogo(g.homeRef, g.home, size);
    if (item.label.startsWith(g.away)) return teamLogo(g.awayRef, g.away, size);
  }
  return g?.leagueLogo ? teamLogo({ logo: g.leagueLogo, abbr: item.league }, item.league, size) : teamLogo(null, item.league, size);
}

// how the market moved on this side since we first saw the line (fair, and the point if it changed)
function moveTag(e) {
  const d = e.fair - e.open, pt = e.openPt != null && e.point != null && Math.abs(e.openPt - e.point) > 1e-6 ? ` (opened ${e.openPt > 0 && /spreads/.test(e.market) ? "+" : ""}${e.openPt})` : "";
  if (pt) return `<span class="pill" title="first seen ${esc(e.openAt || "")}">line moved${pt}</span>`;
  if (Math.abs(d) < 0.01) return `<span class="pill" title="first seen ${esc(e.openAt || "")}">no move</span>`;
  return `<span class="pill ${d > 0 ? "pos" : "neg"}" title="first seen ${esc(e.openAt || "")}: ${prob(e.open)} then, ${prob(e.fair)} now. Moving toward your side means the market agrees.">${d > 0 ? "▲" : "▼"} ${Math.abs(d * 100).toFixed(1)} pts since open</span>`;
}

// the stake the card suggests (the bankroll's Kelly share, half for model or estimated fairs): filled into Novig's slip
const ecStake = (e) => { const k = !e.pickem && e.am != null ? kellyStake(e.fair, decFromAm(e.am), S.settings) : null; return k && (e.model || e.est) ? Math.round(k / 2) : k; };
// One compact card for every edge (Dec 17): the bet and its price, fair and edge, the actions, and one line of why.
// The full reasoning, record pills, model and recent games open under that line.
export function edgeCard(e) {
  const g = S.games.get(e.gameId);
  const href = `#/game/${e.gameId}/${/^(player|batter|pitcher)_/.test(e.market || "") ? "props" : "lines"}`;
  return `<div class="card ec">
    <div class="bet">
      ${betImage(e)}
      <div class="col"><a class="what" href="${e.live ? `#/game/${e.gameId}/live` : href}" style="text-decoration:none">${e.live ? `<span class="pill live">● LIVE</span> ` : ""}${esc(e.label)}</a>
        <span class="sub ellip">${esc(e.matchup)} · ${fmtTime(e.commence)}</span></div>
      <div class="price"><div class="big">${e.pickem ? "pick'em" : odds3(e.am)}</div>${!e.pickem && centsTag(e.am, e.book) ? `<div class="tiny" title="what ${esc(e.bookName)} shows: the contract price${e.book === "kalshi" || /polymarket/.test(e.book) ? " before its fee (the American price includes it)" : ""}">${centsTag(e.am, e.book)} in app</div>` : ""}<div class="tiny muted">${e.pickem ? (e.flex && e.minMult ? `${e.estMult ? `~${e.estMult.toFixed(2)}x est. · ` : ""}take at ≥ ${e.minMult.toFixed(2)}x` : `needs ${prob(e.be ?? 0.5774, 1)}${e.payEst && e.be ? ` · pays ~${(1 / e.be).toFixed(2)}x a pick (est.): check the app` : ""}`) : prob(1 / decFromAm(e.am), 1)}</div><div class="tiny muted" style="margin-top:3px">${bookTag(e.book, e.bookName, 14)}</div>${e.avail != null ? `<div class="tiny ${e.avail < 25 ? "neg" : "muted"}" title="what ${esc(e.bookName)} has on offer at this exact price${e.availSrc === "book" ? " (read from its order book)" : ""}; past it you fill at worse prices">${kUsd(e.avail)} at this price</div>` : e.book === "polymarket_us" ? `<div class="tiny warn" title="Polymarket doesn't send its size with this price and its book wasn't read this run: it can hold only cents. Check the app before relying on it">size unknown</div>` : ""}</div>
    </div>
    <div class="ec-line"><span class="tiny muted">fair ${bothP(e.fair)} · edge <span class="pos">${pct(e.edge)}</span>${e.ev != null ? ` · EV ${pct(e.ev)}` : ""}${e.model ? ` · <span class="pill" title="fair moved from the main line with the stat model">alt line</span>` : ""}${e.est ? ` · <span class="pill" title="nobody quotes the other side, so the fair is estimated (first-scorer markets de-vig across the whole field; others strip each book's measured margin)">est. fair</span>` : ""}</span>${(() => { const k0 = !e.pickem && e.am != null ? kellyStake(e.fair, decFromAm(e.am), S.settings) : null, k = k0 && (e.model || e.est) ? Math.round(k0 / 2) : k0; /* model or estimated fairs: half size */ return k ? `<span class="tiny"><span class="pill s" title="${Math.round((S.settings.kelly ?? 0.25) * 100)}% Kelly at the fair, capped at ${Math.round((S.settings.maxPct ?? 0.05) * 100)}% of the bankroll (set in Ledger > Analysis)">stake $${k}</span></span>` : ""; })()}${e.fastAt ? `<span class="tiny pos" title="this price was re-read from ${esc(e.bookName)} itself">● live price</span>` : ""}</div>
    <div class="ec-act">${openBtn(e, ecStake(e))}<button class="btn sm ghost" data-log='${esc(JSON.stringify({ label: e.label, gameId: e.gameId, league: e.league, matchup: e.matchup, commence: e.commence, market: e.market, side: e.side, point: e.point, player: e.player || null, team: e.team || null, am: e.am, venue: e.book, venueName: e.bookName, fair: e.fair, source: e.live ? "live" : "edge", live: !!e.live, why: e.why?.k || null, whyText: e.why?.t || null }))}'>Log</button>
      ${e.live ? "" : labBtn({ gameId: e.gameId, market: e.market, side: e.side, point: e.point, player: e.player || null, team: e.team || null, pickem: e.pickem ? e.book : null }, { venue: e.book })}</div>
    ${fold(`ec|${fastKey(e)}`, whyBlock(e, { compact: true }) || `<span class="muted">Why it's on the board, and its record</span>`, `${whyBlock(e)}
      <div class="col ec-more" style="gap:4px">${edgeBar(e.edge)}
        ${e.lean || e.avoid ? `<span class="tiny row" style="gap:4px;flex-wrap:wrap">${(e.lean || []).map((c) => `<span class="pill pos" title="on the playbook: ${esc(c.k)} edges have returned ${pct(c.roi)} over ${c.n} graded${c.roiR != null ? `, ${pct(c.roiR)} lately` : ""}">▲ ${esc(c.k)}</span>`).join("")}${(e.avoid || []).map((c) => `<span class="pill neg" title="the record says skip: ${esc(c.k)} edges have returned ${pct(c.roi)} over ${c.n} graded">▼ ${esc(c.k)}</span>`).join("")}</span>` : ""}
        ${e.logicBacked || e.supportBacked ? `<span class="tiny"><span class="pill pos" title="a 5%+ price edge our model backs: in this sport those have held their fair, so it stays on the list even though its line type is muted">model-backed big edge</span></span>` : ""}
        ${e.support != null && e.edge >= 0.03 ? `<span class="tiny"><span class="pill ${e.supBand === "between" || e.supBand === "near" ? "pos" : "neg"}" title="where our model sits from the price (0) to the fair (1): ${e.support.toFixed(2)}. Between 0 and 1.5 the model backs the edge; under 0 it sides with the book; past 1.5 it shares the fair's error (Reports > Model logic)">model ${{ below: "under the price", between: "between price and fair", near: "near the fair", beyond: "past the fair" }[e.supBand]} · ${e.support.toFixed(2)}</span></span>` : ""}
        ${e.track || e.open != null ? `<span class="tiny row" style="gap:6px;flex-wrap:wrap">${e.track ? (e.track.gap != null ? `<span class="pill ${e.track.gap > 0.01 ? "pos" : e.track.gap < -0.01 ? "neg" : ""}" title="how ${esc(e.track.cat)} edges have done: won ${Math.round(e.track.win * 100)}% vs ${Math.round(e.track.exp * 100)}% their fair expected over ${e.track.n} graded${e.track.roi != null ? `, ROI ${pct(e.track.roi)}` : ""}${e.track.roiR != null ? `; lately (recent days weighted most) ROI ${pct(e.track.roiR)}` : ""}">${esc(e.track.cat.replace(/ \(.*\)/, ""))}: won ${Math.round(e.track.win * 100)}% vs ${Math.round(e.track.exp * 100)}% exp</span>`
        : `<span class="pill ${e.track.clv > 0 ? "pos" : e.track.clv < 0 ? "neg" : ""}">track ${pct(e.track.clv)} CLV · ${e.track.n}</span>`) : ""}${e.open != null ? moveTag(e) : ""}</span>` : ""}
        ${e.ctx?.length ? `<span class="tiny muted ellip" title="${esc(e.ctx.join(" · "))}">ⓘ ${esc(e.ctx[0])}${e.ctx.length > 1 ? ` +${e.ctx.length - 1}` : ""}</span>` : ""}
        ${e.last10?.length ? `<span class="l10">${spark(e.last10, e.point, { side: (e.label.match(/ (Over|Under) /) || [])[1] })}<span>last ${e.last10.length}: ${hitRate(e.last10, e.point, (e.label.match(/ (Over|Under) /) || [])[1])}</span></span>` : ""}
        ${e.logic ? `<span class="pill ${e.logic === "agrees" ? "logic-a" : e.logic === "disagrees" ? "logic-d" : ""}" title="Our sports model gives this ${prob(e.modelP, 1)}, a fair price of ${oddsTxtP(e.modelP)}${e.ctx?.length ? ". Context in the model: " + esc(e.ctx.join(" · ")) : ""}">${e.logic === "agrees" ? "▲ logic agrees" : e.logic === "disagrees" ? "▼ logic disagrees" : "• logic neutral"} · model ${bothP(e.modelP)}</span>` : ""}
      </div>`)}
  </div>`;
}

// price ladder for one side of one line: fair on top, then every book sorted by edge
// spec (optional): the bet this side names; each venue row then logs it at that venue's price on a tap
export function ladder(line, side, limit = 8, showAll = false, spec = null) {
  if (!line) return "";
  const rows = line.quotes.filter((q) => q.prices[side]).map((q) => ({ q, p: q.prices[side] }))
    .sort((a, b) => (b.p.edge ?? -9) - (a.p.edge ?? -9));
  const shown = showAll ? rows : rows.filter((r) => r.q.venue || r.q.kind === "sharp" || r.q.kind === "exchange").slice(0, limit);
  const max = Math.max(0.03, ...rows.map((r) => Math.abs(r.p.edge ?? 0)).slice(0, 6));
  let h = `<div class="ladder">`;
  if (line.fair) h += `<div class="lrow fair"><span>Sharp fair</span><span class="px">${oddsP(line.fair[side])}</span><span class="tiny muted">no-vig</span><span></span></div>`;
  for (const { q, p } of shown) {
    const e = p.edge;
    const lg = spec && q.venue ? ` data-log='${esc(JSON.stringify({ ...spec, venue: q.book, venueName: q.name, am: p.allInAm ?? p.am, fair: line.fair?.[side] ?? null }))}' role="button"` : "";
    h += `<div class="lrow ${q.stale ? "stale" : ""} ${lg ? "lg" : ""}"${lg} data-tip="${esc(q.name)}: ${oddsTxt(p.allInAm ?? p.am)}${p.allInAm ? " all-in (fee)" : ""} · edge ${pct(e)}${p.avail != null ? ` · ${kUsd(p.avail)} on offer at this price` : ""}${q.stale ? " · stale" : ""}${lg ? " · tap to log" : ""}">
      <span class="row ellip" style="gap:6px">${bookTag(q.book, q.name, 16)} ${bookPill(q)}</span>
      <span class="px">${odds3(p.allInAm ?? p.am)}${centsTag(p.allInAm ?? p.am, q.book) ? ` <span class="tiny muted">${centsTag(p.allInAm ?? p.am, q.book)}</span>` : ""}${p.avail != null ? ` <span class="tiny ${p.avail < 25 ? "neg" : "muted"}">${kUsd(p.avail)}</span>` : ""}</span>${edgeBar(e, max)}<span class="ed ${e > 0.005 ? "pos" : e < -0.04 ? "neg" : ""}">${pct(e)}</span></div>`;
  }
  return h + `</div>`;
}

// log-a-bet sheet (from edges, lab, picks or promos)
// log a new bet, or edit one already logged (pre.id): odds, stake, venue, promo, and whether the odds typed in already
// include the boost. Editing a settled bet re-figures its profit.
export function logSheet(pre = {}) {
  const venues = VENUES.filter((v) => v.key !== "any"), edit = !!pre.id;
  const settled = ["won", "lost", "push", "void"].includes(pre.status);
  // a bet on a game already in play is a live bet: keep the score and clock when it was placed
  const gid = pre.gameId || pre.legs?.[0]?.gameId, g = gid && S.games.get(gid), lv0 = gid && S.liveGames.get(gid), lv = lv0 && !lv0.final ? lv0 : null;
  const st = lv?.state || (S.live?.games || []).find((x) => x.id === gid)?.state;
  const isLive = edit ? !!pre.live : !!(pre.live || lv || (g && new Date(g.commence) < new Date() && Date.now() - new Date(g.commence) < 5 * 3600000));
  const liveSt = edit ? (pre.liveState || null) : st && st.home?.score != null ? { away: st.away.score, home: st.home.score, detail: st.detail || "", text: `${st.away.score}–${st.home.score} ${st.detail || ""}`.trim() } : null;
  // a bet with no game on our board (politics, economics, anything typed in): Vince types the result and what came back
  const noGame = !gid && !pre.legs?.length && !pre.pickId;
  const res0 = pre._res || (pre.cashedOut ? "cashout" : ["won", "lost", "push", "void"].includes(pre.status) ? (pre.status === "void" ? "push" : pre.status) : "open");
  const paid0 = pre._res ? (pre._res === "won" && pre.dec && pre.stake ? +(pre.stake * pre.dec).toFixed(2) : pre._res === "lost" ? 0 : pre._res === "push" ? pre.stake : "")
    : settled && pre.stake != null && pre.profit != null ? +(pre.stake + pre.profit).toFixed(2) : "";
  const cat0 = NONSPORT.includes(pre.league) ? pre.league : "";
  sheet(`<h3>${edit ? "Check this bet" : "Log a bet"}</h3>
    <div class="col" style="gap:10px">
      <label class="f">Bet<input id="lb-label" value="${esc(pre.label || "")}" placeholder="e.g. Knicks -3.5"></label>
      <div class="fgrid">
        <label class="f">Venue<select id="lb-venue">${venues.map((v) => `<option value="${v.key}" ${v.key === pre.venue ? "selected" : ""}>${esc(v.name)}</option>`).join("")}</select></label>
        <label class="f lb-vother" ${pre.venue === "other" ? "" : "hidden"}>App name<input id="lb-vname" value="${esc(pre.venue === "other" ? pre.venueName || "" : "")}" placeholder="e.g. Kalshi elections, a casino app"></label>
        <label class="f">Odds<input id="lb-odds" inputmode="decimal" value="${pre.am ?? ""}" placeholder="-110 or 52c"><span class="tiny muted lb-conv"></span></label>
        <label class="f">Stake $<input id="lb-stake" inputmode="decimal" value="${pre.stake ?? (!edit && pre.fair != null && pre.am != null ? kellyStake(pre.fair, decFromAm(pre.am), S.settings) || "" : "")}" placeholder="10"></label>
        <label class="f">Promo<select id="lb-promo"><option value="">None</option>${[...S.promos.values()].filter((p) => promoOpen(p) || p.id === pre.promoId).map((p) => `<option value="${p.id}" ${p.id === pre.promoId ? "selected" : ""}>${esc(p.title || p.venueName || "Promo")}</option>`).join("")}</select></label>
        ${noGame ? `<label class="f">Category<select id="lb-cat"><option value="">Sports</option>${NONSPORT.map((c) => `<option ${c === cat0 ? "selected" : ""}>${c}</option>`).join("")}</select></label>
          <label class="f">Result<select id="lb-res">${[["open", "Still open"], ["won", "Won"], ["lost", "Lost"], ["push", "Push / refunded"], ["cashout", "Sold early / cashed out"]].map(([k, t]) => `<option value="${k}" ${k === res0 ? "selected" : ""}>${t}</option>`).join("")}</select></label>
          <label class="f lb-paidf" ${res0 === "open" ? "hidden" : ""}>Paid out $<input id="lb-paid" inputmode="decimal" value="${paid0}" placeholder="total back, 0 if lost"></label>` : ""}
        ${settled && !noGame ? `<label class="f">Result<select id="lb-status">${["won", "lost", "push", "void"].map((s) => `<option ${s === pre.status ? "selected" : ""}>${s}</option>`).join("")}</select></label>` : ""}
      </div>
      ${noGame ? `<p class="tiny muted" style="margin:0">No game on our board, so you settle it: pick the result and type what came back to you (stake included; 0 if it lost). Odds are optional once a payout is in. Kalshi / Polymarket: what landed in your balance.</p>` : ""}
      <label class="row lb-boost" style="gap:8px;align-items:center" ${noGame && !isLive ? "hidden" : ""}><input type="checkbox" id="lb-live" ${isLive ? "checked" : ""}>
        <span class="small">Live bet (placed during the game)${liveSt ? ` <span class="tiny muted">· ${esc(liveSt.text)}</span>` : ""}</span></label>
      <label class="row lb-boost lb-bst" style="gap:8px;align-items:flex-start" hidden><input type="checkbox" id="lb-boostin" ${pre.boostIn ? "checked" : ""} style="margin-top:3px">
        <span class="small">The odds above already include the boost (what the app showed after boosting). Leave unchecked if you typed the normal price.</span></label>
      ${edit && !pre.group ? (() => {           // legs of an arb or middle logged one at a time: pair them so they count as one result
        const cands = [...S.bets.values()].filter((b) => b.id !== pre.id && !b.group && ((pre.gameId && b.gameId === pre.gameId) || (b.date && b.date === pre.date)));
        return cands.length ? `<div class="fgrid"><label class="f" style="grid-column:span 2">Other leg of an arb or middle<select id="lb-pair"><option value="">Not paired</option>${cands.map((b) => `<option value="${b.id}">${esc(b.label)} · ${esc(b.venueName || b.venue || "")} ${oddsTxt(b.am)}</option>`).join("")}</select></label>
          <label class="f">Kind<select id="lb-pairk"><option value="arb">Arb</option><option value="middle">Middle</option></select></label></div>` : ""; })() : ""}
      ${edit && pre.status === "pending" ? (() => {      // logged the wrong side of an over/under leg: switch it here
        const ls = (pre.legs?.length ? pre.legs : [pre]).map((l, i) => [l, i]).filter(([l]) => l.side === "Over" || l.side === "Under");
        return ls.length ? `<div class="col" style="gap:4px"><span class="tiny muted">Wrong side logged? Tick a leg to switch it</span>${ls.map(([l, i]) =>
          `<label class="row lb-boost" style="gap:8px;align-items:center"><input type="checkbox" data-flip="${i}"><span class="small">${esc(l.label || pre.label || "")} <span class="tiny muted">→ ${l.side === "Over" ? "Under" : "Over"}</span></span></label>`).join("")}</div>` : "";
      })() : ""}
      ${edit && pre.status === "pending" ? `<div class="col" style="gap:4px"><label class="f">Left a leg out? Find it to add it<input id="lb-addq" placeholder="e.g. Jadarian Price receiving"></label>
        <div id="lb-addhits" class="col" style="gap:4px"></div><div id="lb-added" class="col" style="gap:4px"></div></div>` : ""}
      ${edit ? "" : `<label class="row lb-boost lb-usedrow" style="gap:8px;align-items:center" hidden><input type="checkbox" id="lb-used"><span class="small">Mark this promo used (it leaves the Promos page)</span></label>`}
      <div class="lb-pay card" style="padding:10px 12px"></div>
      <p class="note" ${noGame ? "hidden" : ""}>Our fair at logging: ${(pre.fairAtLog ?? pre.fair) != null ? prob(pre.fairAtLog ?? pre.fair, 1) : "none"}. Closing line value fills in automatically once grading runs.</p>
      <div class="row"><button class="btn" id="lb-save">${edit ? "Save changes" : "Save bet"}</button><button class="btn ghost" id="lb-cancel">Cancel</button></div>
    </div>`, (el, close) => {
    $("#lb-cancel", el).onclick = close;
    const read = () => {
      const odds = oddsFromInput($("#lb-odds", el).value, $("#lb-venue", el).value), stake = parseFloat($("#lb-stake", el).value), promo = S.promos.get($("#lb-promo", el).value) || null;
      return { odds, stake, promo, boostIn: !!$("#lb-boostin", el).checked };
    };
    // typed result for a no-game bet: { res, paid } (paid = total back; a loss defaults to 0, a push to the stake)
    const readRes = () => {
      if (!noGame) return null;
      const res = $("#lb-res", el).value, raw = $("#lb-paid", el).value.trim(), stake = parseFloat($("#lb-stake", el).value);
      const paid = raw !== "" ? parseFloat(raw.replace(/[$,]/g, "")) : res === "lost" ? 0 : res === "push" && !isNaN(stake) ? stake : NaN;
      return { res, paid };
    };
    const preview = () => {          // what it pays, so a double-counted boost is easy to spot
      const { odds, stake, promo, boostIn } = read(), boost = isBoost(promo);
      const raw = $("#lb-odds", el).value.trim(), ven = $("#lb-venue", el).value, cv = $(".lb-conv", el);
      if (cv) cv.textContent = raw && !isNaN(odds) && odds !== 0 ? `= ${oddsTxt(odds)}${/[c¢%]$|^0?\./i.test(raw) && PRED.has(ven) && (ven === "kalshi" || /polymarket/.test(ven)) ? " after the fee" : ""}${PRED.has(ven) && centsTag(odds, ven) ? ` · ≈ ${centsTag(odds, ven)} in the app` : ""}` : "";
      $(".lb-bst", el).hidden = !boost;
      const ur = $(".lb-usedrow", el);
      if (ur) { ur.hidden = !promo || promo.used || promo.wallet; if (promo && ur.dataset.for !== promo.id) { ur.dataset.for = promo.id; $("#lb-used", el).checked = singleUse(promo); } }
      const rr = readRes();
      if (rr && rr.res !== "open") {
        $(".lb-pay", el).innerHTML = isNaN(rr.paid) || isNaN(stake) ? `<span class="tiny muted">Enter the stake and what was paid out.</span>`
          : `<span class="small">Profit: <b class="${rr.paid - stake >= 0 ? "pos" : "neg"} num">${money(rr.paid - stake)}</b> <span class="tiny muted">(${money(rr.paid)} back on ${money(stake)})</span></span>`;
        return;
      }
      if (isNaN(odds) || isNaN(stake)) { $(".lb-pay", el).innerHTML = `<span class="tiny muted">Enter odds and stake to see the payout.</span>`; return; }
      const b = { stake, dec: decFromAm(odds), boostIn };
      const base = stake * (b.dec - 1), w = settleProfit(b, promo, "won"), l = settleProfit(b, promo, "lost");
      $(".lb-pay", el).innerHTML = `<div class="row" style="justify-content:space-between;gap:10px;flex-wrap:wrap">
        <span class="small">If it wins: <b class="pos num">${money(w)}</b>${boost && w !== base ? ` <span class="tiny muted">(${money(base)} at ${oddsTxt(odds)} + ${money(w - base)} boost)</span>` : boost ? ` <span class="tiny muted">(boost already in the odds)</span>` : ""}</span>
        <span class="small">If it loses: <b class="neg num">${money(l)}</b></span></div>`;
    };
    // adding a leg that was left out: search the board (every game's lines and props), tap to add; saved with the bet
    const added = [];
    const aq = $("#lb-addq", el);
    if (aq) {
      loadAllProps();
      const showAdded = () => { $("#lb-added", el).innerHTML = added.map((l, i) => `<div class="row" style="gap:8px;align-items:center"><span class="pill pos">+ leg</span><span class="small grow">${esc(l.label)}</span><button class="x" data-unadd="${i}">×</button></div>`).join("");
        $$("[data-unadd]", el).forEach((x) => x.onclick = () => { added.splice(+x.dataset.unadd, 1); showAdded(); }); };
      aq.oninput = () => {
        const toks = aq.value.toLowerCase().split(/\s+/).filter(Boolean), out = [];
        if (toks.length) for (const l of boardLegs()) {
          if (l.pickem || new Date(l.commence) < new Date() - 4 * 3600e3) continue;
          if (toks.every((t) => `${l.label} ${l.matchup} ${l.league}`.toLowerCase().includes(t))) out.push(l);
          if (out.length > 300) break;
        }
        out.sort((a, b) => (b.main ? 1 : 0) - (a.main ? 1 : 0));
        const hits = out.slice(0, 6);
        $("#lb-addhits", el).innerHTML = hits.map((l, i) => `<button class="pr-hit" data-addleg="${i}"><span class="grow ellip">${esc(l.label)}</span><span class="tiny muted">${esc(l.league || "")} · ${fmtTime(l.commence)}</span></button>`).join("");
        $$("[data-addleg]", el).forEach((x) => x.onclick = () => {
          const l = hits[+x.dataset.addleg];
          added.push({ label: l.label, gameId: l.gameId, market: l.market, side: l.side, point: l.point ?? null, player: l.player || null, team: l.team || null,
            league: l.league || null, matchup: l.matchup || null, commence: l.commence || null, fair: l.fair ?? null });
          aq.value = ""; $("#lb-addhits", el).innerHTML = ""; showAdded();
        });
      };
    }
    ["lb-odds", "lb-stake", "lb-paid"].forEach((id) => { const x = $("#" + id, el); if (x) x.oninput = preview; });
    if (noGame) $("#lb-res", el).onchange = () => { $(".lb-paidf", el).hidden = $("#lb-res", el).value === "open"; preview(); };
    $("#lb-venue", el).onchange = () => { $(".lb-vother", el).hidden = $("#lb-venue", el).value !== "other"; preview(); };
    ["lb-promo", "lb-boostin"].forEach((id) => $("#" + id, el).onchange = preview);
    preview();
    $("#lb-save", el).onclick = async () => {
      const { odds, stake, boostIn } = read(), rr = readRes(), typed = rr && rr.res !== "open";
      if (!$("#lb-label", el).value.trim() || isNaN(stake)) { toast("Bet and stake are required"); return; }
      if (isNaN(odds) && !typed) { toast("Odds are required (or pick the result and what was paid out)"); return; }
      if (typed && isNaN(rr.paid)) { toast("Type what was paid out (0 if it lost)"); return; }
      const v = venues.find((x) => x.key === $("#lb-venue", el).value);
      const promoId = $("#lb-promo", el).value || null;
      // no odds typed: a win's price is what it paid back on the stake
      const dec = !isNaN(odds) ? decFromAm(odds) : typed && rr.paid > stake && stake > 0 ? rr.paid / stake : null;
      const amv = !isNaN(odds) ? odds : dec ? Math.round(dec >= 2 ? (dec - 1) * 100 : -100 / (dec - 1)) : null;
      const common = { label: $("#lb-label", el).value.trim(), venue: v.key, venueName: v.key === "other" ? ($("#lb-vname", el).value.trim() || "Other app") : v.name, am: amv, dec, stake, promoId,
        boostIn: isBoost(S.promos.get(promoId)) ? boostIn : null, live: !!$("#lb-live", el).checked,
        liveState: $("#lb-live", el).checked ? liveSt : null };
      let bet;
      if (edit) {
        bet = { ...pre, ...common, checkedAt: new Date().toISOString() };
        // switched legs: Over <-> Under on the leg (what grading and the live tracker read) and in the labels
        const flips = $$("[data-flip]", el).filter((x) => x.checked).map((x) => +x.dataset.flip);
        if (flips.length) {
          const sw = (t) => String(t || "").replace(/\b(Over|Under)\b/, (w) => (w === "Over" ? "Under" : "Over"));
          if (pre.legs?.length) {
            bet.legs = pre.legs.map((l, i) => flips.includes(i) ? { ...l, side: l.side === "Over" ? "Under" : "Over", label: sw(l.label) } : l);
            flips.forEach((i) => { bet.label = bet.label.replace(pre.legs[i].label, bet.legs[i].label); });
          } else { bet.side = pre.side === "Over" ? "Under" : "Over"; bet.label = sw(bet.label); }
          bet.fairAtLog = null;          // the chance logged was for the other side
        }
        if (added.length) {             // legs left out: the bet becomes (or stays) a multi-leg entry; label and price stay as typed
          const base = pre.legs?.length ? (bet.legs || pre.legs) : [{ label: String(bet.label).split(" + ")[0], gameId: pre.gameId, market: pre.market, side: bet.side ?? pre.side,
            point: pre.point ?? null, player: pre.player || null, team: pre.team || null, league: pre.league || null, matchup: pre.matchup || null, commence: pre.commence || null }];
          bet.legs = [...base, ...added.filter((a) => !base.some((x) => x.label === a.label))];
          bet.fairAtLog = null;
        }
        const st = $("#lb-status", el)?.value || pre.status;
        if (settled) { bet.status = st; bet.profit = pre.manual && st === pre.status ? pre.profit : settleProfit(bet, promoId ? S.promos.get(promoId) : null, st); }
      } else {
        bet = { id: uid(), createdAt: new Date().toISOString(), date: todayPT(), ...common, status: "pending",
          gameId: pre.gameId || null, league: pre.league || null,
          matchup: pre.matchup || null, commence: pre.commence || null, market: pre.market || null,
          side: pre.side ?? null, point: pre.point ?? null, player: pre.player || null, team: pre.team || null,
          fairAtLog: pre.fair ?? null, legs: pre.legs || null, source: pre.source || "manual", pickId: pre.pickId || null,
          ...(pre.why ? { why: pre.why, whyText: pre.whyText || null } : {}),      // why it was on the board (market.explain kind)
          ...(!pre.gameId && !pre.legs?.length && !pre.pickId ? { manual: true } : {}) };
      }
      if (noGame) {
        delete bet._res;
        const cat = $("#lb-cat", el).value;
        bet.manual = true;
        if (cat) { bet.league = cat; bet.leagues = [cat]; bet.nonSports = true; }
        else if (pre.nonSports) { bet.league = null; bet.leagues = null; bet.nonSports = false; }
        if (typed) {
          const pl = +(rr.paid - stake).toFixed(2);
          bet.status = rr.res === "cashout" ? (pl > 0 ? "won" : pl < 0 ? "lost" : "push") : rr.res;
          bet.profit = pl; bet.cashedOut = rr.res === "cashout"; bet.paidOut = rr.paid;
          bet.settledAt = pre.settledAt && settled ? pre.settledAt : new Date().toISOString();
        } else if (edit && settled) {          // reopened
          bet.status = "pending"; bet.profit = null; bet.settledAt = null; bet.cashedOut = false; bet.paidOut = null;
        }
      }
      const pairId = $("#lb-pair", el)?.value, partner = pairId && S.bets.get(pairId);
      if (partner) {
        const group = { id: uid(), kind: $("#lb-pairk", el).value, n: 2, at: new Date().toISOString() };
        bet.group = { ...group, i: 0 };
        try { await saveBet({ ...partner, group: { ...group, i: 1 } }); } catch (e) { toast("Could not pair: " + e.message); return; }
      }
      const usedP = !edit && promoId && $("#lb-used", el)?.checked ? S.promos.get(promoId) : null;
      try {
        await saveBet(bet);
        if (usedP && !usedP.used) await savePromo({ ...usedP, used: true, usedAt: new Date().toISOString(), usedBy: bet.id });
        toast(partner ? "Paired: they count as one result now" : edit ? "Bet updated" : usedP ? "Bet logged · promo marked used" : "Bet logged"); close();
      } catch (e) { toast("Could not save: " + e.message); }
    };
  });
}

// One tap from a bet to the venue (Dec 17). Where the venue has an add-to-slip link (Novig with the stake filled in, ProphetX,
// Kalshi with the market and side picked) it opens with this exact bet in the slip; the others open the game's page.
// You still confirm the bet in the app: nothing is placed from here. x: an edge or an arb leg; stake in dollars (optional).
const PHONE = typeof navigator !== "undefined" && /iPhone|iPad|iPod|Android/i.test(navigator.userAgent || "");
export const openBtn = (x, stake, short) => {
  const slip = slipLink(x, stake, PHONE), name = x.bookName || x.name || x.book;
  const href = slip || (x.vl && /^https:\/\//.test(x.vl) ? x.vl : null);
  if (!href) return "";
  return `<a class="btn sm ${slip ? "" : "ghost"} open-slip" href="${esc(href)}" target="_blank" rel="noopener" title="${slip ? `Opens ${esc(name)} with this bet in the slip${x.book === "novig" && stake > 0 ? `, $${(+stake).toFixed(2)} filled in` : ""}: you confirm it there` : `Opens this game in ${esc(name)}: find the line there`}">${short ? "" : slip ? "Bet slip " : "Open "}↗</a>`;
};

// a "+ Lab" button: sends the bet (game, market, side, that side's own line, player; pick'em app if any) to the Bet Lab
export const labBtn = (spec, opts = {}, text = "+ Lab") => `<button class="btn sm ghost" title="Open in the Bet Lab" data-tolab='${esc(JSON.stringify({ spec, opts }))}'>${text}</button>`;

export function bindLog(root) {
  root.querySelectorAll("[data-log]").forEach((b) => b.onclick = (ev) => { ev.preventDefault(); logSheet(JSON.parse(b.dataset.log)); });
  root.querySelectorAll("[data-tolab]").forEach((b) => b.onclick = (ev) => { ev.preventDefault(); ev.stopPropagation(); const d = JSON.parse(b.dataset.tolab); addToLab(d.spec, d.opts || {}); toast("Added to the Bet Lab"); });
}

// A section folded by default (explainers, records). Which ones are open is remembered for the session, because every
// data update re-renders the screen and would close them.
const OPEN_FOLDS = new Set();
export const fold = (id, summary, body) => `<details class="fold" data-fold="${esc(id)}" ${OPEN_FOLDS.has(id) ? "open" : ""}><summary>${summary}</summary><div class="fold-b">${body}</div></details>`;
if (typeof document !== "undefined") document.addEventListener("toggle", (ev) => { const d = ev.target; if (d?.dataset?.fold) { if (d.open) OPEN_FOLDS.add(d.dataset.fold); else OPEN_FOLDS.delete(d.dataset.fold); } }, true);
