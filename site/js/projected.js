// Projected profit on open bets (and open picks): each bet's chance right now (final score, live market or live model,
// else the latest sharp fair, else the fair when logged) turned into expected dollars, plus best/worst case and the
// chance of finishing up. Updates with every live pull.
// Bets on the same number are linked, not independent: both sides of a prop, a total, a team total, or the game margin
// (spreads and moneylines). An arb can't win both legs; a middle can. Each linked group gets one consistent set of
// outcomes, so the range, the chance to finish up and the hedge math are exact.
import { S } from "./store.js";
import { esc, money, prob, am, fmtTime, mktName, bookLogo, headshot, teamLogo, odds, oddsTxt, oddsTxtP, TZ, todayPT } from "./util.js";
import { betMath, byFirstStart, firstStart, lastStart } from "./pjmath.js";
import { unitsOf, sections, barOf, scaleOf, histOf, quantOf, picksOf, trackOf } from "./pjview.js";
import { settleProfit } from "./promo.js";
import { sitText } from "./views/live.js";
import { pOver, pOverRow } from "./dist.js";

const N = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]/g, "");
const phi = (x) => 0.5 * (1 + erf(x / Math.SQRT2));
function erf(x) { const s = Math.sign(x); x = Math.abs(x); const t = 1 / (1 + 0.3275911 * x);
  return s * (1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x)); }

// the line in a game doc for this leg (spreads are stored as the home side's handicap)
export function findLine(lines, home, leg) {
  const base = (leg.market || "").replace("alternate_", "");
  for (const l of lines || []) {
    if ((l.market || "").replace("alternate_", "") !== base) continue;
    if (!l.fair && !l.model) continue;
    if (leg.team && l.team && N(l.team) !== N(leg.team)) continue;
    const pt = l.point;
    if (base.startsWith("spreads")) {
      const want = N(leg.side) === N(home) ? leg.point : leg.point != null ? -leg.point : null;
      if (want == null || pt == null || Math.abs(pt - want) > 1e-6) continue;
    } else if (leg.point != null && pt != null && Math.abs(pt - leg.point) > 1e-6) continue;
    return l;
  }
  return null;
}
const sideKey = (obj, side) => obj ? Object.keys(obj).find((k) => N(k) === N(side)) : null;

export function findProp(docs, leg) {
  for (const d of docs || []) {
    if (d.market !== leg.market) continue;
    for (const r of d.rows || []) {
      if (N(r.player) !== N(leg.player) || (leg.point != null && r.point != null && Math.abs(r.point - leg.point) > 1e-6)) continue;
      return r;
    }
  }
  return null;
}

function propEst(docs, leg) {
  if (leg.point == null || !["Over", "Under"].includes(leg.side)) return null;
  for (const d of docs || []) {
    if (d.market !== leg.market) continue;
    const r = (d.rows || []).find((x) => N(x.player) === N(leg.player) && x.mean != null);
    if (!r) continue;
    const po = pOverRow(leg.market, r, leg.point, S.games.get(leg.gameId)?.sport || d.sport || "");
    return po == null ? null : leg.side === "Over" ? po : 1 - po;
  }
  return null;
}

// NFL pick'em fantasy score (PrizePicks scoring): no book prices it, so its mean is built from the player's sharp prop
// means (engine build.fantasy_mean_nfl; keep in sync). TDs: player_tds' mean, else -ln(1 - P(anytime TD)).
const FANTASY_NFL = { player_pass_yds: 0.04, player_pass_tds: 4, player_pass_interceptions: -1, player_rush_yds: 0.1,
  player_reception_yds: 0.1, player_receptions: 1, player_tds: 6 };
function fantasyEst(docs, leg) {
  if (leg.point == null || !["Over", "Under"].includes(leg.side)) return null;
  const sport = S.games.get(leg.gameId)?.sport || docs.find((d) => d.sport)?.sport || "";
  if (!/americanfootball/.test(sport)) return null;
  const m = {}; let yes = null;
  for (const d of docs) {
    const r = (d.rows || []).find((x) => N(x.player) === N(leg.player) && (d.market === "player_anytime_td" || x.mean != null));
    if (!r) continue;
    if (d.market === "player_anytime_td") yes = r.fair?.Yes ?? null;
    else if (d.market in FANTASY_NFL && m[d.market] == null) m[d.market] = r.mean;
  }
  if (!["player_pass_yds", "player_rush_yds", "player_reception_yds", "player_receptions"].some((k) => m[k] != null)) return null;
  if (m.player_tds == null && yes > 0 && yes < 1) m.player_tds = -Math.log(1 - yes);
  const mean = Object.entries(FANTASY_NFL).reduce((t, [k, w]) => t + w * (m[k] || 0), 0);
  const po = pOver("player_fantasy_points", mean, leg.point, sport);
  return po == null ? null : { p: leg.side === "Over" ? po : 1 - po, mean: Math.round(mean * 10) / 10 };
}

// football first-quarter / first-half props with no book row: full-game sharp mean x the period's share (engine livebets
// PERIOD_SHARE; keep in sync). Books' 1Q pass-yard means ran 19-25% of the full game on Nov 26 2026.
const PERIOD_SHARE = { _q1: 0.23, _1h: 0.52, _h1: 0.52 };
function periodEst(docs, leg) {
  if (leg.point == null || !["Over", "Under"].includes(leg.side)) return null;
  const m = /^(.*?)(_q1|_1h|_h1)$/.exec(leg.market || "");
  if (!m) return null;
  const sport = S.games.get(leg.gameId)?.sport || docs.find((d) => d.sport)?.sport || "";
  if (!/americanfootball/.test(sport)) return null;
  for (const d of docs) {
    if (d.market !== m[1]) continue;
    const r = (d.rows || []).find((x) => N(x.player) === N(leg.player) && x.mean != null);
    if (!r) continue;
    const mean = r.mean * PERIOD_SHARE[m[2]], po = pOver(leg.market, mean, leg.point, sport);
    if (po == null) return null;
    return { p: leg.side === "Over" ? po : 1 - po, mean: Math.round(mean * 10) / 10 };
  }
  return null;
}

// result from a final score (game lines only)
function fromFinal(f, leg) {
  if (!f || f.home?.score == null || leg.player) return null;
  const hs = f.home.score, as_ = f.away.score, base = (leg.market || "").replace("alternate_", "");
  const g = S.games.get(leg.gameId);
  const homeName = g?.home || f.home.name;
  const isHome = N(leg.side) === N(homeName) || N(leg.side) === N(f.home.name);
  if (base === "h2h") return hs === as_ ? 0.5 : (hs > as_) === isHome ? 1 : 0;
  if (base === "spreads" && leg.point != null) { const m = (isHome ? hs - as_ : as_ - hs) + leg.point; return m === 0 ? 0.5 : m > 0 ? 1 : 0; }
  if (base === "totals" && leg.point != null) { const t = hs + as_; return t === leg.point ? 0.5 : (t > leg.point) === (leg.side === "Over") ? 1 : 0; }
  // hockey 3-way (regulation): the first three periods of the line score decide it; Draw = it went to overtime
  if (base === "h2h_3_way" && (fin3(f) || g?.sport?.startsWith?.("icehockey"))) {
    const hl = f.home.line, al = f.away.line;
    if (!Array.isArray(hl) || !Array.isArray(al) || hl.length < 3 || al.length < 3) return null;
    const rh = +hl[0] + +hl[1] + +hl[2], ra = +al[0] + +al[1] + +al[2];
    if (leg.side === "Draw") return rh === ra ? 1 : 0;
    return rh === ra ? 0 : (rh > ra) === isHome ? 1 : 0;
  }
  return null;
}
const fin3 = (f) => f?.league === "NHL" || String(f?.sport || "").startsWith("icehockey");

// live normal approximation for basketball and football when the exact line isn't quoted live
const SD = { NBA: [12.5, 18.5], WNBA: [11, 15], NFL: [13.5, 13], NCAAF: [15.5, 15] };
function fromLiveModel(d, leg) {
  const m = d?.model, sd = SD[d?.league];
  if (!m || leg.point == null || (!sd && m.sdMargin == null)) return null;
  // the live model's own spread of outcomes for the time left, else the full-game sd scaled by time left
  const k = Math.sqrt(Math.max(0.02, m.left ?? 1)), base = (leg.market || "").replace("alternate_", "");
  const sM = m.sdMargin ?? (sd ? sd[0] * k : null), sT = m.sdTotal ?? (sd ? sd[1] * k : null);
  if (base === "spreads" && m.margin != null && sM) {
    const isHome = N(leg.side) === N(d.home), mar = isHome ? m.margin : -m.margin;
    return 1 - phi((-leg.point - mar) / sM);
  }
  if (base === "totals" && m.total != null && sT) { const po = 1 - phi((leg.point - m.total) / sT); return leg.side === "Over" ? po : 1 - po; }
  return null;
}

// bets logged before legs carried market/side/point: read them from the label the Bet Lab wrote
const PROPW = { walks: "batter_walks", hits: "batter_hits", "hits runs rbis": "batter_hits_runs_rbis", "total bases": "batter_total_bases",
  strikeouts: "pitcher_strikeouts", "earned runs": "pitcher_earned_runs", "total saves": "player_total_saves", rbis: "batter_rbis",
  "runs scored": "batter_runs_scored", "home runs": "batter_home_runs", outs: "pitcher_outs", "hits allowed": "pitcher_hits_allowed" };
export function resolveLeg(leg) {
  if (!leg || (leg.market && leg.side)) return leg;
  const text = String(leg.label || "").trim().replace(/\s*\([^)]*\)\s*$/, "");
  const g = S.games.get(leg.gameId) || S.liveGames.get(leg.gameId);
  const team = (x) => g && [g.home, g.away].find((t) => N(t) === N(x));
  let m;
  if ((m = text.match(/^(Over|Under) (\d+(?:\.\d+)?)$/))) return { ...leg, market: "totals", side: m[1], point: +m[2] };
  if ((m = text.match(/^(.+) ML$/)) && team(m[1])) return { ...leg, market: "h2h", side: team(m[1]), point: null };
  if ((m = text.match(/^(.+) ([+-]\d+(?:\.\d+)?)$/)) && team(m[1])) return { ...leg, market: "spreads", side: team(m[1]), point: +m[2] };
  if ((m = text.match(/^(.+) (Over|Under) (\d+(?:\.\d+)?)$/)) && team(m[1])) return { ...leg, market: "team_totals", side: m[2], point: +m[3], team: team(m[1]) };
  if ((m = text.match(/^(.+?) (Over|Under|More|Less) (\d+(?:\.\d+)?) ([a-z0-9 ]+)$/i))) {
    const words = m[4].toLowerCase().trim(), sd = m[2].toLowerCase();
    const doc = [...S.props.values()].find((d) => d.id === leg.gameId && mktName(d.market) === words);
    return { ...leg, market: doc?.market || PROPW[words] || `player_${words.replace(/ /g, "_")}`, side: sd === "more" || sd === "over" ? "Over" : "Under", point: +m[3], player: m[1] };
  }
  return leg;
}
// _done: the engine's result for a leg whose game is final while the rest of the bet is still open (a parlay across days)
// an open pick as a bet for project(): units at the best in-range play-to price, else goodAt
const decA = (a) => a > 0 ? 1 + a / 100 : 1 + 100 / -a;
export function pickAsBet(p) {
  if (p.kind === "entry") {       // a pick'em entry: the legs are the bet, paid at the entry's multiplier
    if (!p.mult || !(p.legs || []).length) return null;
    const a = p.mult >= 2 ? Math.round((p.mult - 1) * 100) : Math.round(-100 / (p.mult - 1));
    return { ...p, label: p.selection, dec: p.mult, am: a, venue: p.venue, venueName: p.venueName || p.venue, stake: p.units };
  }
  const ins = (p.playTo || []).filter((v) => v.inRange && typeof v.price === "number");
  const best = ins.length ? ins.reduce((x, y) => (decA(y.price) > decA(x.price) ? y : x)) : null;
  const a = best ? best.price : p.goodAt;
  return a == null ? null : { ...p, label: p.selection, dec: decA(a), am: a, venue: best?.venue, venueName: best?.name || best?.venue };
}
export const betLegs = (b) => (b.legs && b.legs.length ? b.legs : [b]).map((x, i) => ({ ...resolveLeg(x), _k: `${b.id}#${i}`, _done: b.legsDone?.[i] ?? b.legsDone?.[String(i)] ?? null }));

// Last known numbers per leg and per game: a live pull that comes back without a game or its props must not wipe
// what we already knew. Running stats and scores never go backwards, a cleared line stays cleared, and the last live
// reading is kept (up to 3 hours) until a newer live number or the final arrives.
const memo = new Map(), stMemo = new Map();
const RANK = { final: 5, live: 4, "live market": 3, "live model": 3, "last pre-game": 1, now: 1, "his last games": 1, "when logged": 0, "no price": 0 };
const legKey = (l) => [l.gameId, l.market, l.side, l.point, l.player, l.team].join("|");
export function gameState(gid) {
  const st = S.liveGames.get(gid)?.state || (S.live?.games || []).find((x) => x.id === gid)?.state;
  const old = stMemo.get(gid);
  if (st) {
    const keep = old && old.st && ["home", "away"].some((h) => (old.st[h]?.score ?? 0) > (st[h]?.score ?? 0));
    if (!keep) stMemo.set(gid, { st, at: Date.now() });
    return keep ? old.st : st;
  }
  return old && Date.now() - old.at < 3 * 3600000 ? old.st : null;
}

export function legNow(leg) {
  const raw = legRaw(leg), k = legKey(leg), old = memo.get(k);
  let r = raw;
  if (old && raw.src !== "final") {
    const fresh = Date.now() - old.at < 3 * 3600000;
    if (old.cashed) r = { ...old };                                           // already won or lost on the stat
    else if (fresh && (RANK[raw.src] ?? 0) < 3 && (RANK[old.src] ?? 0) >= 3) r = { ...old, held: true };
    else if (raw.cur != null && old.cur != null && raw.cur < old.cur) r = { ...raw, cur: old.cur, proj: Math.max(raw.proj ?? 0, old.proj ?? 0) || raw.proj };
  }
  // a running stat or total past the line settles the leg: over = won, under = lost
  if (r.cur != null && leg.point != null && r.cur > leg.point && ["Over", "Under", "Yes", "No"].includes(leg.side)) {
    r = { ...r, p: leg.side === "Over" || leg.side === "Yes" ? 1 : 0, cashed: true };
  }
  if (!r.held && (RANK[r.src] ?? 0) >= 3 || r.cashed) memo.set(k, { ...r, at: r.held ? old.at : Date.now() });
  return r;
}

function legRaw(leg) {
  const dn = leg._done;
  if (dn && (dn.y != null || dn.void)) return { p: dn.void || dn.y == null ? 0.5 : dn.y, src: "final", cur: dn.stat ?? null, done: true, dnp: !!dn.void };
  const fin = S.finals.find((x) => x.gameId === leg.gameId);
  const fr = fromFinal(fin, leg);
  if (fr != null) return { p: fr, src: "final" };
  const d = S.liveGames.get(leg.gameId);
  if (d?.final && d.state?.home?.score != null) {     // just finished, not graded yet: the final score decides it
    const fr2 = fromFinal({ home: { score: d.state.home.score, name: d.home }, away: { score: d.state.away.score, name: d.away } }, leg);
    if (fr2 != null) return { p: fr2, src: "final" };
  }
  if (d) {
    const bl = leg._k && d.betLegs?.[leg._k];       // the engine's numbers for this exact leg: box-score stat every live run
    if (bl && bl.p != null) return { p: bl.p, src: d.final ? "final" : "live", cur: bl.cur, proj: bl.proj, dnp: bl.dnp };
    if (leg.player) {
      const r = findProp(d.props, leg);
      if (bl && bl.cur != null && !(r?.live)) {
        const k0 = r && sideKey(r.fair, leg.side);
        if (k0 && r.fair[k0] != null) return { p: r.fair[k0], src: "live market", cur: bl.cur, proj: bl.proj };
      }
      const k = r && (sideKey(r.live, leg.side) || sideKey(r.fair, leg.side));
      if (r?.live && sideKey(r.live, leg.side)) return { p: r.live[sideKey(r.live, leg.side)], src: "live", cur: r.live.cur, proj: r.live.proj };
      if (k && r.fair?.[k] != null) return { p: r.fair[k], src: "live market" };
    } else {
      const l = findLine(d.lines, d.home, leg);
      const k = l && (sideKey(l.fair, leg.side) || sideKey(l.model, leg.side));
      const st = d.state, base = (leg.market || "").replace("alternate_", "");
      const cur = st && st.home?.score != null && base.startsWith("totals") ? st.home.score + st.away.score
        : st && st.home?.score != null && base.startsWith("team_totals") ? (N(leg.team) === N(d.home) ? st.home.score : st.away.score) : null;
      if (l && k) return { p: l.fair?.[k] ?? l.model?.[k], src: "live", cur };
      const lm = fromLiveModel(d, leg);
      if (lm != null) return { p: lm, src: "live model", cur };
    }
  }
  const g = S.games.get(leg.gameId);
  if (g && !leg.player) {
    const l = findLine(g.lines, g.home, leg), k = l && sideKey(l.fair, leg.side);
    if (k) return { p: l.fair[k], src: new Date(g.commence) < new Date() ? "last pre-game" : "now" };
  }
  if (leg.player) {
    const docs = [...S.props.values()].filter((x) => x.id === leg.gameId);
    const r = findProp(docs, leg), k = r && sideKey(r.fair, leg.side);
    if (k) return { p: r.fair[k], src: "now" };
    // a line no book prices (a pick'em app's own number): the player's sharp mean from his priced line, at this number
    const e = propEst(docs, leg);
    if (e != null) return { p: e, src: "now" };
    // NFL fantasy score: built from his sharp yardage / catches / TD prices
    if ((leg.market || "").replace("_alternate", "") === "player_fantasy_points") {
      const fe = fantasyEst(docs, leg);
      if (fe) return { p: fe.p, src: "now", est: true, fantasyMean: fe.mean };
    }
    // football 1Q / 1H prop no book prices (1Q rush yards): the full-game sharp mean x the period's share
    const pe = periodEst(docs, leg);
    if (pe) return { p: pe.p, src: "now", est: true, periodMean: pe.mean };
    // a stat no sportsbook prices at all (faceoffs won, pick'em-only markets): the engine's estimate from his last games
    // (history.py histFair; never a fair, so it never makes an edge), marked as an estimate
    const kh = r && sideKey(r.histFair, leg.side);
    if (kh) return { p: r.histFair[kh], src: "his last games", est: true, histN: r.histN, histMean: r.histMean };
  }
  return { p: leg.fair ?? null, src: "when logged" };
}

// one open bet: chance now, what it pays, expected value
export function project(b, promo, units = false) {
  const legs = betLegs(b).filter((x) => x.gameId);
  let p = 1, srcs = [], known = true;
  for (const leg of legs) {
    const r = legNow({ ...leg, fair: leg.fair ?? (legs.length === 1 ? b.fairAtLog ?? b.fair : null) });
    if (r.p == null) { known = false; break; }
    p *= r.p === 0.5 && r.src === "final" ? 1 : r.p;          // a pushed leg drops out of a parlay
    srcs.push({ ...r, leg });
  }
  const win = units ? (b.units || 0) * (b.dec - 1) : settleProfit(b, promo, "won");
  const lose = units ? -(b.units || 0) : settleProfit(b, promo, "lost");
  if (!legs.length || !known) {
    if (b.fairAtLog != null || b.fair != null) { p = b.fairAtLog ?? b.fair; srcs = [{ src: "when logged" }]; }
    // no chance anywhere (a leg no book prices and no fair logged: soccer shots on a pick'em app, Dec 26): the bet is still
    // money at risk, so it is listed at the chance its own price implies instead of being left off the card
    else if (b.dec > 1 && (win || lose)) { p = 1 / b.dec; srcs = [{ src: "no price" }]; }
    else return null;
  }
  const push = legs.length === 1 && srcs[0]?.src === "final" && srcs[0]?.p === 0.5;
  if (push) return { b, p: null, ev: 0, win: 0, lose: 0, srcs, push: true };
  return { b, p, ev: p * win + (1 - p) * lose, win, lose, srcs };
}

// the number a single bet rides on, so bets on the same number can be linked: {key, t, up} means the bet wins when
// that number ends above t (up) or below t. Game margin = home score minus away score.
function specOf(r) {
  if (r.push || r.p == null) return null;
  // a parlay whose other legs already won (or pushed) rides on its last leg alone, so a hedge on that leg links to it
  const done = (x) => (x.src === "final" && (x.p === 1 || x.p === 0.5)) || (x.cashed && x.p === 1);
  const legs = r.srcs.filter((x) => x.leg), open = legs.length > 1 ? legs.filter((x) => !done(x)) : legs;
  if (open.length !== 1) return null;                 // other parlays stay on their own
  const leg = open[0].leg, gid = leg.gameId, side = leg.side;
  if (!gid || !leg.market) return null;
  const base = leg.market.replace("alternate_", "");
  if (leg.player) {
    const nm = `${leg.player} ${mktName(base)}`, key = `${gid}|${base}|${N(leg.player)}`;
    if (["Over", "Under"].includes(side) && leg.point != null) return { key, t: +leg.point, up: side === "Over", name: nm };
    if (["Yes", "No"].includes(side)) return { key, t: leg.point ?? 0.5, up: side === "Yes", name: nm };
    return null;
  }
  const g = S.games.get(gid) || S.liveGames.get(gid);
  if (/^(team_)?totals/.test(base) && ["Over", "Under"].includes(side) && leg.point != null)
    return { key: `${gid}|${base}|${N(leg.team)}`, t: +leg.point, up: side === "Over", name: base.startsWith("team") ? `${leg.team} points` : `${g ? `${g.away} @ ${g.home} ` : ""}total` };
  if (/^(spreads|h2h)(_[a-z0-9]+)?$/.test(base) && g) {
    const per = base.replace(/^(spreads|h2h)/, "");
    if (base.startsWith("h2h") && (g.lines || []).some((l) => (l.market || "").startsWith("h2h") && (l.outcomes || []).includes("Draw"))) return null;
    const home = N(side) === N(g.home), away = N(side) === N(g.away);
    const pt = base.startsWith("h2h") ? 0 : leg.point;
    if ((!home && !away) || pt == null) return null;
    const key = `${gid}|margin${per}`, name = `${g.home} margin${per ? ` (${per.slice(1)})` : ""}`;
    return home ? { key, t: -pt, up: true, name } : { key, t: +pt, up: false, name };   // home covers when margin > -pt; away when margin < pt
  }
  return null;
}

// one linked group: the chance the number ends above each line (from every bet's own chance, made consistent: it can
// only fall as the line rises), then what the group pays in each stretch between the lines
function linked(rs) {
  const T = [...new Set(rs.map((r) => r.spec.t))].sort((a, b) => a - b);
  let blocks = T.map((t) => { const v = rs.filter((r) => r.spec.t === t).map((r) => (r.spec.up ? r.p : 1 - r.p)); return { v: v.reduce((a, b) => a + b, 0) / v.length, w: v.length, n: 1 }; });
  for (let i = 0; i < blocks.length - 1;) {        // pool adjacent violators: survival must not rise
    if (blocks[i + 1].v > blocks[i].v + 1e-12) {
      const a = blocks[i], b = blocks[i + 1], w = a.w + b.w;
      blocks.splice(i, 2, { v: (a.v * a.w + b.v * b.w) / w, w, n: a.n + b.n });
      if (i > 0) i--;
    } else i++;
  }
  const sv = blocks.flatMap((b) => Array(b.n).fill(Math.max(0, Math.min(1, b.v))));
  const regions = [];
  for (let i = 0; i <= T.length; i++) {
    const p = (i === 0 ? 1 : sv[i - 1]) - (i === T.length ? 0 : sv[i]);
    const x = i === 0 ? T[0] - 0.25 : i === T.length ? T.at(-1) + 0.25 : (T[i - 1] + T[i]) / 2;
    const label = i === 0 ? `under ${T[0]}` : i === T.length ? `over ${T.at(-1)}` : `${T[i - 1]} to ${T[i]}`;
    const pay = rs.reduce((s2, r) => s2 + ((r.spec.up ? x > r.spec.t : x < r.spec.t) ? r.win : r.lose), 0);
    regions.push({ p: Math.max(0, p), x, label, pay });
  }
  for (const r of rs) {                            // each bet's chance, consistent with the group
    r.p = regions.reduce((s2, g) => s2 + ((r.spec.up ? g.x > r.spec.t : g.x < r.spec.t) ? g.p : 0), 0);
    r.ev = r.p * r.win + (1 - r.p) * r.lose;
  }
  return { name: rs[0].spec.name, rows: rs, regions };
}

const conv = (a, b) => {
  const m = new Map();
  for (const [x, p] of a) for (const [y, q] of b) { if (p * q < 1e-12) continue; const k = Math.round((x + y) * 100) / 100; m.set(k, (m.get(k) || 0) + p * q); }
  if (m.size <= 4000) return m;
  const ks = [...m.keys()], lo = Math.min(...ks), w = (Math.max(...ks) - lo) / 2000 || 1, out = new Map();     // coarser buckets, same mass
  for (const [x, p] of m) { const k = Math.round((lo + Math.round((x - lo) / w) * w) * 100) / 100; out.set(k, (out.get(k) || 0) + p); }
  return out;
};

// every open bet together: linked groups as one outcome each, everything else independent
export function summary(rows, settled = 0) {
  const groups = new Map(), comps = [];
  for (const r of rows) { r.spec = specOf(r); r.link = null; if (r.spec) { if (!groups.has(r.spec.key)) groups.set(r.spec.key, []); groups.get(r.spec.key).push(r); } }
  const links = [];
  for (const [, rs] of groups) {
    if (rs.length < 2) { rs.forEach((r) => (r.spec = null)); continue; }
    const L = linked(rs);
    rs.forEach((r) => (r.link = L));
    links.push(L);
    comps.push(L.regions.map((g) => [g.pay, g.p]));
  }
  for (const r of rows) if (!r.link) comps.push(r.push || r.p == null ? [[0, 1]] : [[r.win, r.p], [r.lose, 1 - r.p]]);
  let dist = new Map([[0, 1]]);
  for (const c of comps) dist = conv(dist, c);
  const live = (c) => c.filter(([, p]) => p > 1e-9).map(([x]) => x);
  const best = comps.reduce((s2, c) => s2 + Math.max(...live(c)), 0), worst = comps.reduce((s2, c) => s2 + Math.min(...live(c)), 0);
  const ev = comps.reduce((s2, c) => s2 + c.reduce((a, [x, p]) => a + x * p, 0), 0);
  let up = 0, upDay = 0;
  for (const [x, p] of dist) { if (x > 0.005) up += p; if (x + settled > 0.005) upDay += p; }
  return { ev, best, worst, up, upDay, links, dist: [...dist], live: rows.filter((r) => r.srcs.some((x) => /live|final/.test(x.src))).length };
}

// where a leg stands right now: score, what it still needs, where it's headed
const fmtN = (x) => Number.isInteger(+x) ? `${+x}` : (+x).toFixed(1);
export function progress(leg, r) {
  const pg = progress0(leg, r);
  return r.held ? { ...pg, held: true } : pg;
}
function progress0(leg, r) {
  if (r.src === "final") {
    const res = r.p === 1 ? "Won" : r.p === 0 ? "Lost" : "Push";
    const st0 = gameState(leg.gameId), fs = st0?.home?.score != null ? ` · final ${st0.away.score}–${st0.home.score}` : "";
    const stat = leg.player && r.cur != null ? ` · finished with ${fmtN(r.cur)} (${leg.side === "Under" || leg.side === "No" ? "under" : "over"} ${leg.point})${r.dnp ? " · didn't play: check if the app voids it" : ""}` : fs;
    return { cls: r.p === 1 ? "pos" : r.p === 0 ? "neg" : "", icon: r.p === 1 ? "✓" : r.p === 0 ? "✗" : "=", text: `${res}${stat}${r.done ? " · final" : " · grading soon"}`, bar: { done: r.p } };
  }
  const d = S.liveGames.get(leg.gameId), st = gameState(leg.gameId);
  const g = S.games.get(leg.gameId);
  if (!st) return { cls: "muted", icon: "○", text: (g ? `Starts ${fmtTime(g.commence)}` : "Not started") + (r && r.est && r.histN ? ` · no book prices this: est. from his last ${r.histN} games (avg ${r.histMean})` : "") + (r && r.fantasyMean != null ? ` · no book prices fantasy score: ${r.fantasyMean} expected from his yards, catches and TD prices` : "") + (r && r.periodMean != null ? ` · no book prices this period: ${r.periodMean} expected (his full-game average x the period's usual share)` : ""), bar: { cur: 0, line: null, proj: null } };
  const base = (leg.market || "").replace("alternate_", ""), pt = leg.point, m = d?.model || {};
  const over = leg.side === "Over" || leg.side === "Yes";
  const bar = (cur, target, proj) => {      // how far along: filled to now, tick at the line, dot at the projected finish
    const hi = Math.max(target, proj ?? 0, cur) * 1.12 || 1;
    return { cur: cur / hi, line: target / hi, proj: proj != null ? Math.min(1, proj / hi) : null };
  };
  if (leg.player) {
    if (r.cur == null) return { cls: "muted", icon: "●", text: "In play · live stat appears with the next live pull", bar: { cur: 0, line: 0.9, proj: null } };
    const cur = r.cur, proj = r.proj;
    if (over) {
      if (cur > pt) return { cls: "pos", icon: "✓", text: `${fmtN(cur)} · already over ${pt}`, bar: bar(cur, pt, proj) };
      const need = Math.floor(pt) + 1 - cur;
      return { cls: proj != null && proj > pt ? "pos" : "neg", icon: "●", text: `${fmtN(cur)} of ${pt} · needs ${fmtN(need)} more${proj != null ? ` · on pace for ${fmtN(proj)}` : ""}`, bar: bar(cur, pt, proj) };
    }
    if (cur > pt) return { cls: "neg", icon: "✗", text: `${fmtN(cur)} · already over ${pt}`, bar: bar(cur, pt, proj) };
    const room = Math.ceil(pt) - 1 - cur;
    return { cls: proj != null && proj < pt ? "pos" : "neg", icon: "●", text: `${fmtN(cur)} of ${pt} · room for ${fmtN(Math.max(0, room))} more${proj != null ? ` · on pace for ${fmtN(proj)}` : ""}`, bar: bar(cur, pt, proj) };
  }
  let hs = st.home?.score, as_ = st.away?.score;
  if ((hs == null || as_ == null) && Array.isArray(st.players) && st.players.length === 2 && base !== "h2h") {
    // tennis: game spreads and totals count games (sets carry no score field); a tiebreak counts as one game
    const hm = d?.home || g?.home, pl = st.players, hi = N(pl[0].name) === N(hm) ? 0 : 1, sum = (p) => (p.sets || []).reduce((a, b) => a + (+b || 0), 0);
    hs = sum(pl[hi]); as_ = sum(pl[1 - hi]);
  }
  if (hs == null || as_ == null) return { cls: "muted", icon: "●", text: "In play" };
  const home = d?.home || g?.home, isHome = N(leg.side) === N(home);
  const ab = (h) => (h ? (d?.homeRef || g?.homeRef)?.abbr : (d?.awayRef || g?.awayRef)?.abbr) || (h ? "home" : "away");
  const me = isHome ? hs : as_, them = isHome ? as_ : hs, diff = me - them, who = ab(isHome);
  const lead = diff > 0 ? `${who} up ${fmtN(diff)}` : diff < 0 ? `${who} down ${fmtN(-diff)}` : "Tied";
  const projM = m.margin != null ? (isHome ? m.margin : -m.margin) : null;
  // margin bar: centre = the result needed (win, or cover), filled to where it stands, dot at the model's finish
  const SCALE = { NHL: 3, MLB: 4, NBA: 14, WNBA: 12, NFL: 14, NCAAF: 17 }[d?.league || g?.league] ?? 3;
  const mbar = (cushion, projC) => { const sc = Math.max(SCALE, Math.abs(cushion), Math.abs(projC ?? 0)) * 1.15; return { div: true, v: cushion / sc, proj: projC != null ? projC / sc : null }; };
  if (base === "h2h") return { cls: diff > 0 ? "pos" : diff < 0 ? "neg" : "", icon: "●", text: `${lead}${projM != null ? ` · model finish ${projM > 0 ? "+" : ""}${fmtN(Math.round(projM * 10) / 10)}` : ""}`, bar: mbar(diff, projM) };
  if (base.startsWith("spreads") && pt != null) {
    const cover = diff + pt;
    return { cls: cover > 0 ? "pos" : "neg", icon: "●", bar: mbar(cover, projM != null ? projM + pt : null), text: `${lead} · ${cover > 0 ? `covering ${pt > 0 ? "+" : ""}${pt} by ${fmtN(cover)}` : `${fmtN(-cover)} short of ${pt > 0 ? "+" : ""}${pt}`}${projM != null ? ` · model finish ${projM > 0 ? "+" : ""}${fmtN(Math.round(projM * 10) / 10)}` : ""}` };
  }
  if ((base.startsWith("totals") || base.startsWith("team_totals")) && pt != null) {
    const team = base.startsWith("team_totals");
    const cur = team ? (N(leg.team) === N(home) ? hs : as_) : hs + as_;
    const proj = team ? null : m.total ?? null;
    const lab = team ? `${leg.team?.split(" ").pop()} have ${fmtN(cur)}` : `Total ${fmtN(cur)}`;
    if (over) {
      if (cur > pt) return { cls: "pos", icon: "✓", text: `${lab} · already over ${pt}`, bar: bar(cur, pt, proj) };
      return { cls: proj != null && proj > pt ? "pos" : "neg", icon: "●", text: `${lab} · needs ${fmtN(Math.floor(pt) + 1 - cur)} more${proj != null ? ` · model finish ${fmtN(Math.round(proj * 10) / 10)}` : ""}`, bar: bar(cur, pt, proj) };
    }
    if (cur > pt) return { cls: "neg", icon: "✗", text: `${lab} · already over ${pt}`, bar: bar(cur, pt, proj) };
    return { cls: proj != null && proj < pt ? "pos" : "neg", icon: "●", text: `${lab} · room for ${fmtN(Math.max(0, Math.ceil(pt) - 1 - cur))} more${proj != null ? ` · model finish ${fmtN(Math.round(proj * 10) / 10)}` : ""}`, bar: bar(cur, pt, proj) };
  }
  return { cls: "muted", icon: "●", text: lead };
}
function barHtml(b) {
  if (!b) return `<span></span>`;
  if (b.done != null) return `<span class="pj-trk"><i style="width:100%"></i></span>`;
  if (b.div) {        // diverging around the needed result
    const v = Math.max(-1, Math.min(1, b.v)), x = 50 + v * 50;
    return `<span class="pj-trk div"><s style="left:50%"></s><i style="left:${Math.min(50, x).toFixed(1)}%;width:${Math.abs(x - 50).toFixed(1)}%"></i>${b.proj != null ? `<b style="left:${(50 + Math.max(-1, Math.min(1, b.proj)) * 50).toFixed(1)}%"></b>` : ""}</span>`;
  }
  return `<span class="pj-trk"><i style="width:${(Math.min(1, b.cur) * 100).toFixed(1)}%"></i>${b.line != null ? `<s style="left:${(b.line * 100).toFixed(1)}%"></s>` : ""}${b.proj != null ? `<b style="left:${(b.proj * 100).toFixed(1)}%"></b>` : ""}</span>`;
}
export const progressHtml = (pg) => `<div class="pj-pg ${pg.cls}"><span class="pj-ic">${pg.icon}</span><span class="pj-tx">${esc(pg.text)}${pg.held ? ` <span class="tiny muted">(last live reading)</span>` : ""}</span>${barHtml(pg.bar)}</div>`;

// the other side of a leg at the best price Vince can get, with its fair (live if the game is on)
function opposite(leg) {
  const d = S.liveGames.get(leg.gameId), g = S.games.get(leg.gameId);
  if (leg.player) {
    const docs = [...(d?.props || []), ...[...S.props.values()].filter((x) => x.id === leg.gameId)];
    const r = findProp(docs, leg); if (!r) return null;
    const opp = ["Over", "Under"].find((o) => o !== leg.side && (r.bestVenue?.[o] || r.fair?.[o] != null)); if (!opp) return null;
    const q = r.bestVenue?.[opp]; return q ? { label: `${leg.player} ${opp} ${r.point ?? ""}`, q, fair: r.fair?.[opp] } : null;
  }
  for (const src of [d, g]) {
    if (!src) continue;
    const l = findLine(src.lines, src.home, leg); if (!l) continue;
    const opp = (l.outcomes || []).find((o) => N(o) !== N(leg.side)); const q = opp && l.bestVenue?.[opp];
    if (q) { const pt = /spreads/.test(l.market) ? ` ${(opp === src.home ? l.point : -l.point) > 0 ? "+" : ""}${opp === src.home ? l.point : -l.point}` : /totals/.test(l.market) ? ` ${l.point}` : " ML";
      return { label: `${opp}${pt}`, q, fair: (l.fair || {})[opp] }; }
  }
  return null;
}
// a parlay down to its last leg: what it takes to lock a profit, and what that costs in expectation
function hedgeHtml(b, r, legs) {
  const open = legs.filter((x) => !(x.p >= 0.999));
  if (open.length !== 1 || legs.some((x) => x.p === 0)) return "";
  const o = opposite(open[0].leg); if (!o || !o.q?.cost) return "";
  const pay = settleProfit(b, b.promoId ? S.promos.get(b.promoId) : null, "won") + (b.stake || 0), dh = 1 / o.q.cost;
  const H = pay / dh, lock = pay - (b.stake || 0) - H, cost = o.fair != null ? H * (1 - o.fair * dh) : null;
  if (!(H > 0)) return "";
  const half = H / 2;
  return `<div class="pj-hedge"><b>Down to one leg.</b> To lock a result: bet <b>${money(H)}</b> on ${esc(o.label)} at ${bookLogo(o.q.book, o.q.name, 14)} ${esc(o.q.name)} <b class="num">${odds(o.q.am)}</b>
    → <b class="${lock >= 0 ? "pos" : "neg"}">${money(lock)}</b> either way${cost != null ? ` · costs about ${money(cost)} in expectation (it's a bet at ${prob(o.q.cost)} on a ${prob(o.fair)} side)` : ""}.
    <span class="tiny muted">Half hedge (${money(half)}): ${money(pay - b.stake - half)} if the parlay hits, ${money(half * dh - half - b.stake)} if not. Letting it ride keeps the full ${money(pay - b.stake)} at ${prob(open[0].p)}.</span></div>`;
}

// the picture for a leg: player headshot, else the team's logo, else the league's
function legImg(leg, size = 26) {
  const g = S.games.get(leg.gameId) || S.liveGames.get(leg.gameId);
  if (leg.player) {
    const r = findProp([...S.props.values()].filter((x) => x.id === leg.gameId), { ...leg, point: null }) || findProp(S.liveGames.get(leg.gameId)?.props, { ...leg, point: null });
    return headshot({ player: leg.player, headshot: r?.headshot }, size);
  }
  const t = leg.team || leg.side;
  if (g && t && N(t) === N(g.home)) return teamLogo(g.homeRef, g.home, size);
  if (g && t && N(t) === N(g.away)) return teamLogo(g.awayRef, g.away, size);
  return teamLogo(g?.leagueLogo ? { logo: g.leagueLogo, abbr: leg.league } : null, leg.league || g?.league || "", size);
}
// a ring for the chance right now (the faint tick on the ring is where it started)
function ring(p, was, cls) {
  const R = 19, C = 2 * Math.PI * R, v = Math.max(0, Math.min(1, p ?? 0));
  const tick = was != null ? (() => { const a = was * 2 * Math.PI - Math.PI / 2; return `<line x1="${24 + Math.cos(a) * 15}" y1="${24 + Math.sin(a) * 15}" x2="${24 + Math.cos(a) * 23}" y2="${24 + Math.sin(a) * 23}" class="pj-rt"/>`; })() : "";
  return `<svg class="pj-ring ${cls}" viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="${R}" class="pj-rb"/>
    <circle cx="24" cy="24" r="${R}" class="pj-rf" stroke-dasharray="${(v * C).toFixed(1)} ${C.toFixed(1)}" transform="rotate(-90 24 24)"/>${tick}
    <text x="24" y="28" text-anchor="middle">${p == null ? "–" : Math.round(v * 100)}</text></svg>`;
}

const pctUp = (x) => (x > 0.995 && x < 0.99995 ? ">99%" : x < 0.005 && x > 0.00005 ? "<1%" : `${Math.round(x * 100)}%`);
// dayOf(b): the Pacific day a bet belongs to (its last game). With it, "today" counts only bets whose last game is today:
// what settled today plus today's open bets, never a bet that settles another day or one graded late from yesterday.
// "Show the math" under each open bet (Dec 17): the fair now in all three price formats on the closed line, and inside it the
// price taken, its break-even, the fair when logged, where the chance now comes from (each leg of a parlay), and the
// expected-value sum. Open state is kept across the card's minute-by-minute re-renders.
const OPEN_MATH = new Set();
// The card's views (Dec 24): by settle day, by game, or biggest swing first; each bet one line that opens. "By pick"
// (Dec 25) turns it round: every open leg one line, with what rides on it across all the bets it is in. The view and
// the open rows are kept across the card's minute-by-minute re-renders (the view for the session).
const VIEWS = [["day", "By day"], ["game", "By game"], ["swing", "Biggest swing"], ["pick", "By pick"]];
let VIEW = "day";
try { const v = sessionStorage.getItem("sl.pjview"); if (VIEWS.some(([k]) => k === v)) VIEW = v; } catch { /* no storage here: the default view */ }
const OPEN_ROW = new Set();
let SEL_BAR = null;          // the Range histogram's tapped bar (its index), kept across re-renders
if (typeof document !== "undefined") {
  document.addEventListener("click", (ev) => {              // tap a bar: its result and chance on the line under the bars (no re-render)
    const c = ev.target?.closest?.("[data-pjh]");
    if (!c) return;
    const k = +c.dataset.pjh, box = c.closest(".pj-big"), out = box?.querySelector(".pj-hread");
    SEL_BAR = SEL_BAR === k ? null : k;
    box?.querySelectorAll("[data-pjh]").forEach((x) => x.classList.toggle("on", +x.dataset.pjh === SEL_BAR));
    if (out) out.innerHTML = SEL_BAR == null ? out.dataset.d : c.dataset.r;      // data-r was built with esc() by the card
  });
  document.addEventListener("toggle", (ev) => {
    const d = ev.target;
    if (d?.dataset?.pjm) { if (d.open) OPEN_MATH.add(d.dataset.pjm); else OPEN_MATH.delete(d.dataset.pjm); }
    if (d?.dataset?.pjr) { if (d.open) OPEN_ROW.add(d.dataset.pjr); else OPEN_ROW.delete(d.dataset.pjr); }
  }, true);
  document.addEventListener("click", (ev) => {
    const t = ev.target?.closest?.("[data-pjv]");
    if (!t || !VIEWS.some(([k]) => k === t.dataset.pjv)) return;
    VIEW = t.dataset.pjv;
    try { sessionStorage.setItem("sl.pjview", VIEW); } catch { /* the view still changes for this page */ }
    window.dispatchEvent(new Event("hashchange"));          // the app re-renders the screen it is on
  });
}
const fairTxt = (p) => p >= 0.9995 ? "100% (won)" : p <= 0.0005 ? "0% (lost)" : oddsTxtP(p);
function mathFold(r, fmt) {
  if (r.push || r.p == null) return "";
  const b = r.b, was = b.fairAtLog ?? b.fair ?? null, id = String(b.id || b.label || "");
  const legs = r.srcs.map((x) => ({ label: x.leg?.label, p: x.p ?? r.p, src: x.src, est: x.est, held: x.held }));
  const m = betMath({ p: r.p, was, win: r.win, lose: r.lose, legs }, fmt, fairTxt);
  const price = b.am != null ? `<div class="pjm-r"><span class="k">Your price</span><b class="num">${esc(oddsTxt(b.am))}</b>${b.promoId ? `<span class="n">paid out with the promo attached</span>` : ""}</div>` : "";
  return `<details class="fold pj-math" data-pjm="${esc(id)}" ${OPEN_MATH.has(id) ? "open" : ""}><summary><span>Fair now <b class="num">${esc(fairTxt(r.p))}</b> <span class="tiny">· break-even ${(m.be * 100).toFixed(1)}%</span></span><span class="tiny">the math</span></summary>
    <div class="fold-b">${price}${m.rows.map((x) => `<div class="pjm-r"><span class="k">${esc(x.k)}</span><b class="num">${esc(x.v)}</b>${x.n ? `<span class="n">${esc(x.n)}</span>` : ""}</div>`).join("")}</div></details>`;
}

// The game page's My bets tab (Dec 25) follows one game's picks; these link to it from the card's rows and game headers.
const gameName = (id) => { const g = S.games.get(id) || S.liveGames.get(id); return g ? `${g.awayRef?.abbr || g.away} @ ${g.homeRef?.abbr || g.home}` : ""; };
export const trackHref = (id) => (id && (S.games.has(id) || S.liveGames.has(id)) ? `#/game/${encodeURIComponent(id)}/bets` : "");
const trackLinks = (ids) => { const xs = [...new Set(ids)].filter((id) => trackHref(id));
  return xs.length ? `<div class="pj-tl tiny"><span class="muted">Follow in the game:</span>${xs.map((id) => `<a href="${esc(trackHref(id))}">${esc(gameName(id))} ›</a>`).join("")}</div>` : ""; };
const toneOf = (x) => (x > 0.004 ? "pos" : x < -0.004 ? "neg" : "");
const signedBy = (fmt) => (x) => { const t = fmt(x); return /^[+-]/.test(t) || !(x > 0.004) ? t : `+${t}`; };
const swBar = (u, m) => { const { l, r, e } = barOf(u, m), n1 = Math.min(r, 50), p0 = Math.max(l, 50);
  return `<span class="pj-swb"><i class="n" style="left:${l.toFixed(1)}%;width:${Math.max(0, n1 - l).toFixed(1)}%"></i><i class="p" style="left:${p0.toFixed(1)}%;width:${Math.max(0, r - p0).toFixed(1)}%"></i><i class="z"></i><b style="left:${e.toFixed(1)}%"></b></span>`; };

const ptDay = (iso) => (iso ? new Date(iso).toLocaleDateString("en-CA", { timeZone: TZ }) : "");
const dayName = (d, today) => (!d ? "Date not known" : d === today ? "Today" : new Date(`${d}T12:00:00Z`).toLocaleDateString("en-US", { timeZone: "UTC", weekday: "short", month: "short", day: "numeric" }));

export function projectedCard({ items, title, fmt = money, units = false, settledToday = 0, dayOf = null, today = null }) {
  const rows = items.map((b) => project(b, b.promoId ? S.promos.get(b.promoId) : null, units)).filter(Boolean);
  if (!rows.length) return "";
  const todayRows = dayOf ? rows.filter((r) => dayOf(r.b) === today) : rows;
  const sDay = dayOf ? summary(todayRows, units ? 0 : settledToday) : null;
  const s = summary(rows, units ? 0 : settledToday);
  const dayEv = sDay ? sDay.ev : s.ev, upDay = sDay ? sDay.upDay : s.upDay, later = rows.length - todayRows.length;
  const day = settledToday + dayEv, locked = s.best - s.worst < 0.01;
  // what settled today counts in the headline tiles (Dec 24): projected, chance to finish up, the range and its bars
  const settled = units ? 0 : settledToday || 0, total = s.ev + settled, lo = s.worst + settled, hi = s.best + settled, hasSet = Math.abs(settled) > 0.005;
  const distAll = s.dist.map(([x, pr]) => [x + settled, pr]);
  const startOf = (id) => (id && ((S.games.get(id) || {}).commence || (S.liveGames.get(id) || {}).commence)) || null;
  const order = byFirstStart(startOf);
  rows.sort((a, b) => order(a.b, b.b));          // by each bet's earliest leg, soonest first (Dec 22)
  // range bar: worst to best with the projection marked
  const span = (hi - lo) || 1, at = (x) => Math.max(0, Math.min(100, (x - lo) / span * 100));
  // how likely each total is (Dec 24): bars over the range bar on the same worst-to-best scale, losses left of zero
  const H = locked ? [] : histOf(distAll, lo, hi), topBar = H.reduce((a, b) => (b.p > (a?.p || 0) ? b : a), null);
  const hLab = (b) => (b.n === 1 || Math.abs(b.hi - b.lo) < 0.005 ? fmt(b.lo) : `${fmt(b.lo)} to ${fmt(b.hi)}`);      // one result, or the bar's real span
  const hRead = (b) => `<b class="num">${esc(hLab(b))}</b>: ${pctUp(b.p)} chance · ${pctUp(b.c)} to end here or lower`;
  const shown = H.map((b, k) => ({ ...b, k })).filter((b) => b.p > 0.00005), sel = shown.find((b) => b.k === SEL_BAR);
  const hist = H.length ? `<div class="pj-hist" role="group" aria-label="How likely each total result is, from the worst case to the best">${shown.map((b) =>
    `<span class="c ${sel === b ? "on" : ""}" data-pjh="${b.k}" data-r="${esc(hRead(b))}" title="${esc(`${hLab(b)}: ${pctUp(b.p)}`)}" style="left:${b.l.toFixed(2)}%;width:${b.w.toFixed(2)}%"><i class="${b.x1 <= 0.005 ? "n" : "p"}" style="height:${Math.max(5, b.h * 100).toFixed(0)}%"></i></span>`).join("")}</div>` : "";
  const exact = shown.length && shown.every((b) => b.n === 1);
  const histNote = H.length && topBar ? `<div class="pj-hread tiny" aria-live="polite" data-d="Tap a bar for its result and chance.">${sel ? hRead(sel) : "Tap a bar for its result and chance."}</div>
    <div class="s">Taller bar = more likely. Half the time it ends between <b class="num">${fmt(quantOf(distAll, 0.25))}</b> and <b class="num">${fmt(quantOf(distAll, 0.75))}</b>; most often ${esc(hLab(topBar))} (${pctUp(topBar.p)}).</div>
    <details class="fold pj-math pj-hall" data-pjm="pj-hist-all" ${OPEN_MATH.has("pj-hist-all") ? "open" : ""}><summary><span>Every ${exact ? "result" : "bar"} and its chance</span><span class="tiny">${shown.length} ${exact ? "results" : "bars"}</span></summary>
      <div class="fold-b">${shown.map((b) => `<div class="pjh-r"><span class="num">${esc(hLab(b))}</span><span class="bar"><i class="${b.x1 <= 0.005 ? "n" : "p"}" style="width:${Math.max(2, b.h * 100).toFixed(0)}%"></i></span><b class="num">${pctUp(b.p)}</b></div>`).join("")}</div></details>` : "";
  // the views: every bet (or linked group) one line, grouped by settle day / game, or listed by swing
  const now = today || todayPT();
  const meta = (b) => ({ day: (dayOf ? dayOf(b) : ptDay(lastStart(b, startOf))) || "", start: firstStart(b, startOf),
    games: [...new Set(betLegs(b).map((l) => l.gameId).filter(Boolean))] });
  const U = unitsOf(rows, meta), M = scaleOf(U), secs = sections(U, VIEW);
  const sg = signedBy(fmt), tone = toneOf;
  const noun = (n) => `${n} ${units ? "pick" : "bet"}${n === 1 ? "" : "s"}`;
  const bar = (u, m = M) => swBar(u, m);
  const swing = (u, m = M) => `<span class="pj-sw"><span class="num ${tone(u.worst)}">${sg(u.worst)}</span>${bar(u, m)}<span class="num ${tone(u.best)}">${sg(u.best)}</span><span class="pj-rev">exp. <b class="num ${tone(u.ev)}">${sg(u.ev)}</b></span></span>`;
  const dayTag = (u) => (VIEW === "swing" ? `<b>${esc(dayName(u.day, now))}</b> · ` : "");      // in the flat list each line says when it settles
  const when = (b, live) => (live ? ` · <span class="pill live">● live</span>` : gameState(b.gameId) ? "" : firstStart(b, startOf) ? ` · ${fmtTime(firstStart(b, startOf))}` : "");
  const payTxt = (b, r) => (units ? `${b.units}u to win ${fmt(r.win)}` : `${money(b.stake)} to win ${money(r.win)}`);
  // what a ticket showed before: each leg's live progress, the hedge for a parlay down to one leg, the math
  const body = (r) => { const b = r.b, legs = r.srcs.filter((x) => x.leg), multi = legs.length > 1;
    return `<div class="pj-legs">${legs.map((x) => {
      const lst = gameState(x.leg.gameId);
      return `<div class="pj-leg">${legImg(x.leg, 26)}<div class="col" style="gap:3px;min-width:0">
        ${multi ? `<span class="small ellip">${esc(x.leg.label || "")}${lst ? ` <span class="tiny muted">· ${lst.away?.score ?? ""}–${lst.home?.score ?? ""} ${esc(sitText(lst, x.leg.league || b.league))}</span>` : ""}</span>`
          : lst ? `<span class="tiny muted">${lst.away?.score ?? ""}–${lst.home?.score ?? ""} ${esc(sitText(lst, b.league))}</span>` : ""}
        ${progressHtml(progress(x.leg, x))}</div></div>`;
    }).join("")}</div>${!units && multi ? hedgeHtml(b, r, legs) : ""}${mathFold(r, fmt)}${units ? "" : trackLinks(legs.map((x) => x.leg.gameId))}`; };
  const chance = (r) => { const was = r.b.fairAtLog ?? r.b.fair, d = r.p != null && was != null ? r.p - was : null, cls = r.p == null ? "" : r.p >= 0.6 ? "pos" : r.p <= 0.35 ? "neg" : "mid";
    return { cls, html: `<span class="pj-rc" title="chance now${was != null ? ` (was ${prob(was)})` : ""}">${r.push ? `<span class="pill">push</span>` : ring(r.p, was, cls)}
      ${d != null && Math.abs(d) >= 0.03 ? `<span class="tiny ${d > 0 ? "pos" : "neg"}">${d > 0 ? "▲" : "▼"} ${Math.round(Math.abs(d) * 100)}</span>` : ""}</span>` }; };
  const betRow = (u) => { const r = u.rows[0], b = r.b, legs = r.srcs.filter((x) => x.leg), multi = legs.length > 1, c = chance(r);
    const live = r.srcs.some((x) => /live/.test(x.src)), pg = live && legs.length === 1 ? progress(legs[0].leg, legs[0]) : null;
    return `<details class="pj-row ${c.cls ? `tk-${c.cls}` : ""}" data-pjr="${esc(u.key)}" ${OPEN_ROW.has(u.key) ? "open" : ""}><summary>
        <span class="pj-ven">${bookLogo(b.venue || "any", b.venueName || b.venue || "", 28)}</span>
        <span class="pj-rn"><b class="ellip">${multi ? `${legs.length}-leg parlay${b.label ? `: ${esc(b.label)}` : ""}` : esc(b.label || b.selection)}</b>
          <span class="tiny muted ellip">${dayTag(u)}${[b.am != null ? `<b class="num">${esc(oddsTxt(b.am))}</b>` : "", b.venueName ? esc(b.venueName) : ""].filter(Boolean).join(" · ")}${when(b, live)}</span>
          ${pg ? `<span class="tiny ellip">${esc(pg.text)}</span>` : ""}</span>
        ${c.html}${swing(u)}</summary>
      <div class="pj-body">${body(r)}</div></details>`; };
  const groupRow = (u) => { const same = u.best - u.worst < 0.005, live = u.rows.some((r) => r.srcs.some((x) => /live/.test(x.src)));
    const kind = u.locked ? `<span class="pill s">locked</span>` : u.worst >= -0.005 ? `<span class="pill s">no loss</span>` : `<span class="pill">not locked</span>`;
    const also = u.also.map((g) => ` · <b class="num ${tone(g.pay)}">${sg(g.pay)}</b> if it lands ${esc(g.label)} (${g.p < 0.005 ? "<1%" : prob(g.p)})`).join("");
    return `<details class="pj-row pj-grp ${u.worst >= -0.005 ? "tk-pos" : "tk-mid"}" data-pjr="${esc(u.key)}" ${OPEN_ROW.has(u.key) ? "open" : ""}><summary>
        <span class="pj-ven pj-two">${u.rows.slice(0, 2).map((r) => bookLogo(r.b.venue || "any", r.b.venueName || r.b.venue || "", 20)).join("")}</span>
        <span class="pj-rn"><b class="ellip">${esc(u.name)}</b>
          <span class="tiny muted ellip">${dayTag(u)}${u.rows.length} ${units ? "picks" : "bets"} on the same number${when(u.rows[0].b, live)}</span></span>
        <span class="pj-rc">${kind}</span>
        ${u.locked ? `<span class="pj-sw one"><span><b class="num ${tone(u.worst)}">${sg(u.worst)}</b>${same ? " either way" : ` to <b class="num ${tone(u.best)}">${sg(u.best)}</b>`}<span class="muted">${also}</span></span></span>`
          : `${swing(u)}${also ? `<span class="pj-sw one tiny muted"><span>also${also}</span></span>` : ""}`}</summary>
      <div class="pj-body"><div class="pj-lr">${u.regions.map((g) => `<span class="pj-lc"><span class="tiny muted">${esc(g.label)} · ${prob(g.p)}</span><b class="num ${g.pay >= 0 ? "pos" : "neg"}">${fmt(g.pay)}</b></span>`).join("")}</div>
        ${u.rows.map((r) => { const b = r.b, c = chance(r); return `<div class="pj-gb"><span class="pj-ven">${bookLogo(b.venue || "any", b.venueName || b.venue || "", 24)}</span>
          <span class="pj-rn"><b class="ellip">${esc(b.label || b.selection)}</b><span class="tiny muted ellip">${[b.am != null ? `<b class="num">${esc(oddsTxt(b.am))}</b>` : "", payTxt(b, r), b.venueName ? esc(b.venueName) : ""].filter(Boolean).join(" · ")}</span></span>${c.html}</div>${body(r)}`; }).join("")}</div></details>`; };
  // By pick (Dec 25): one line a leg. Left = what the bets it is in lose if it misses, right = what they are worth if it
  // hits (their other legs still have to land), the dot = their expected result now.
  const picks = VIEW === "pick" ? picksOf(rows, startOf) : [], MP = scaleOf(picks);
  const pickRow = (u) => { const lst = gameState(u.gameId), cls = u.p >= 0.6 ? "pos" : u.p <= 0.35 ? "neg" : "mid", live = /live/.test(u.src.src || "");
    const pg = live ? progress(u.leg, u.src) : null, was = u.leg.fair ?? null;
    return `<details class="pj-row tk-${cls}" data-pjr="${esc(u.key)}" ${OPEN_ROW.has(u.key) ? "open" : ""}><summary>
        <span class="pj-ven">${legImg(u.leg, 28)}</span>
        <span class="pj-rn"><b class="ellip">${esc(u.name)}</b>
          <span class="tiny muted ellip">in ${noun(u.n)} · ${units ? fmt(u.staked).replace(/^\+/, "") : money(u.staked)} staked${live ? ` · <span class="pill live">● live</span>` : lst ? "" : u.start ? ` · ${esc(dayName(ptDay(u.start), now))} ${fmtTime(u.start)}` : ""}</span>
          ${pg ? `<span class="tiny ellip">${esc(pg.text)}</span>` : ""}</span>
        <span class="pj-rc" title="chance now${was != null ? ` (was ${prob(was)})` : ""}">${ring(u.p, was, cls)}</span>
        ${swing(u, MP)}</summary>
      <div class="pj-body"><div class="pj-legs"><div class="pj-leg">${legImg(u.leg, 26)}<div class="col" style="gap:3px;min-width:0">
          ${lst ? `<span class="tiny muted">${lst.away?.score ?? ""}–${lst.home?.score ?? ""} ${esc(sitText(lst, u.leg.league))}</span>` : ""}${progressHtml(progress(u.leg, u.src))}</div></div></div>
        <div class="tiny muted">If it misses these lose <b class="num neg">${sg(u.worst)}</b>. If it hits they are worth <b class="num ${tone(u.best)}">${sg(u.best)}</b> on average, and <b class="num pos">${sg(u.top)}</b> if every other leg lands too.</div>
        ${u.bets.map((x) => { const r = x.row, b = r.b, others = r.srcs.filter((y) => y.leg).length - 1;
          return `<div class="pj-gb"><span class="pj-ven">${bookLogo(b.venue || "any", b.venueName || b.venue || "", 24)}</span>
            <span class="pj-rn"><b class="ellip">${esc(b.label || b.selection || "")}</b><span class="tiny muted ellip">${[b.am != null ? `<b class="num">${esc(oddsTxt(b.am))}</b>` : "", payTxt(b, r), b.venueName ? esc(b.venueName) : "",
              others > 0 ? (x.q >= 0.9995 ? "its other legs are in" : `other ${others === 1 ? "leg" : `${others} legs`} ${prob(x.q)} to land`) : "on its own"].filter(Boolean).join(" · ")}</span></span>
            <span class="pj-rc"><span class="tiny muted">rides on it</span><b class="num">${sg(x.swing).replace(/^\+/, "")}</b></span></div>`; }).join("")}${units ? "" : trackLinks([u.gameId])}</div></details>`; };
  const pickHead = () => { const inBets = new Set(picks.flatMap((u) => u.bets.map((x) => x.row.b.id))).size, out = rows.length - inBets;
    return `<div class="pj-sec"><div class="h"><b>Every pick, most riding on it first</b></div>
      <div class="tiny muted">${picks.length} pick${picks.length === 1 ? "" : "s"} across ${noun(inBets)}${out > 0 ? ` · ${noun(out)} not listed (settled legs only, or no pick to follow)` : ""}. A parlay counts under each of its legs, so these do not add up to the total.</div></div>`; };
  const secHead = (sec) => {
    let name = "Biggest swing first", sub = "";
    if (VIEW === "day") name = dayName(sec.key, now);
    else if (VIEW === "game") {
      const g = sec.key && sec.key !== "*" ? S.games.get(sec.key) || S.liveGames.get(sec.key) : null, st = g ? gameState(sec.key) : null, b0 = sec.units[0]?.rows[0]?.b || {};
      name = sec.key === "*" ? "Across games" : g ? `${g.away} @ ${g.home}` : (sec.key && b0.matchup) || "Other";
      sub = st ? `${st.away?.score ?? ""}–${st.home?.score ?? ""} ${sitText(st, g?.league || b0.league)}` : sec.start ? `${dayName(ptDay(sec.start), now)} ${fmtTime(sec.start)}` : "";
    }
    if (VIEW === "day" && sec.key === now && hasSet) sub = `${fmt(settled)} already settled`;
    const href = !units && VIEW === "game" ? trackHref(sec.key) : "";
    return `<div class="pj-sec"><div class="h">${href ? `<a class="pj-ga" href="${esc(href)}"><b>${esc(name)}</b></a>` : `<b>${esc(name)}</b>`}${sub ? `<span class="tiny muted">${esc(sub)}</span>` : ""}${href ? `<a class="chip sm pj-go" href="${esc(href)}">Track picks ›</a>` : ""}</div>
      <div class="tiny muted">${noun(sec.n)} · ${units ? fmt(sec.staked).replace(/^\+/, "") : money(sec.staked)} staked · projected <b class="num ${tone(sec.ev)}">${sg(sec.ev)}</b> · worst <b class="num ${tone(sec.worst)}">${sg(sec.worst)}</b> · best <b class="num ${tone(sec.best)}">${sg(sec.best)}</b></div></div>`;
  };
  return `<div class="card col pj" style="gap:12px">
    <div class="row" style="justify-content:space-between;flex-wrap:wrap;gap:6px"><b>${esc(title)}</b>
      <span class="tiny muted">${s.live ? `<span class="pill live">● ${s.live} in play</span> ` : ""}${(() => {
        // when the engine's watcher last wrote these games (it keeps going every minute, app open or not)
        const ts = rows.flatMap((r) => r.srcs.map((x) => S.liveGames.get(x.leg?.gameId || r.b.gameId)?.updated)).filter(Boolean).sort();
        if (!ts.length) return "updates every minute once a game starts";
        const mins = Math.max(0, Math.round((Date.now() - Date.parse(ts.at(-1))) / 60000));
        return `<span class="${mins > 5 ? "neg" : ""}">updated ${mins < 1 ? "just now" : `${mins} min ago`}</span> · every minute`;
      })()}</span></div>
    <div class="pj-top">
      <div class="pj-big"><div class="k">Projected</div><div class="v ${total >= 0 ? "pos" : "neg"}">${fmt(total)}</div>
        <div class="s">${hasSet ? `${fmt(settled)} settled today + ${fmt(s.ev)} on ${rows.length} open` : `on ${rows.length} open`}${!units && dayOf && later ? ` · today alone ${fmt(day)} (${todayRows.length} open today, ${later} settle another day)` : ""}</div></div>
      <div class="pj-big"><div class="k">Chance to finish up</div><div class="v">${pctUp(s.upDay)}</div><div class="pj-meter"><i style="width:${(s.upDay * 100).toFixed(0)}%"></i></div>
        ${!units && (hasSet || later) ? `<div class="s">${hasSet ? "counts what settled today" : ""}${hasSet && later ? " · " : ""}${later ? `today's bets alone: ${pctUp(upDay)}` : ""}</div>` : ""}</div>
      <div class="pj-big wide"><div class="k">Range${hasSet ? ` <span class="tiny" style="text-transform:none;letter-spacing:0">· with ${fmt(settled)} settled today</span>` : ""}</div>${locked ? `<div class="v ${total >= 0 ? "pos" : "neg"}" style="font-size:18px">${fmt(total)} locked</div><div class="s">every open result pays the same</div>`
        : `${hist}<div class="pj-range">${lo < 0 && hi > 0 ? `<span class="z" style="left:${at(0)}%"></span>` : ""}<b style="left:${at(total)}%"></b></div>
        <div class="row tiny" style="justify-content:space-between"><span class="${lo >= 0 ? "pos" : "neg"}">${fmt(lo)} worst case</span><span class="${hi >= 0 ? "pos" : "neg"}">${fmt(hi)} best case</span></div>${histNote}`}</div>
    </div>
    <div class="pj-views" role="tablist" aria-label="How the open bets are grouped">${VIEWS.map(([k, t]) => `<button type="button" class="chip sm ${k === VIEW ? "on" : ""}" data-pjv="${k}" role="tab" aria-selected="${k === VIEW}">${t}</button>`).join("")}</div>
    <div class="col" style="gap:8px">${VIEW === "pick" ? `${pickHead()}${picks.map(pickRow).join("") || `<div class="tiny muted">No open pick to follow yet.</div>`}`
      : secs.map((sec) => `${secHead(sec)}${sec.units.map((u) => (u.kind === "group" ? groupRow(u) : betRow(u))).join("")}`).join("")}</div>
    <div class="tiny muted">${VIEW === "pick" ? "Each line is one pick across every bet it is in. It runs from what those bets lose if the pick misses to what they are worth if it hits (their other legs still have to land); the dot is their expected result now, and bars share one scale. Tap a pick for its live progress and the bets it sits in, each with how much rides on this pick. The ring is the pick's chance right now." : `Each line runs from what the bet loses to what it wins (the middle tick is zero, the dot the expected result); bars share one scale, so a longer bar is a bigger swing. Tap a line for its legs, live progress and the math. Bets on the same number are one line, and a middle landing (shown beside it) is left out of the section totals. The ring is the chance right now (its tick is where it started).`}</div>
  </div>`;
}

// The game page's "My bets" tab (Dec 25, Vince: "track picks within a game I'm watching"): every pick of the open bets
// that sits in this game, by player (the game's own lines first), each with its live progress on the closed line,
// its chance now and what rides on it across the bets it is in; a decided pick stays listed as in or lost. A row opens
// to its bets and what each still needs (other legs here or in another game). items: the open bets (all of them).
export function gameTracker({ items, gameId, fmt = money }) {
  const rows = items.map((b) => project(b, b.promoId ? S.promos.get(b.promoId) : null, false)).filter(Boolean)
    .filter((r) => r.srcs.some((x) => x.leg && x.leg.gameId === gameId));
  if (!rows.length) return "";
  const s = summary(rows), T = trackOf(rows, gameId);          // summary() links bets on the same number first
  if (!T.nBets) return "";
  const sg = signedBy(fmt), tone = toneOf, picks = T.groups.flatMap((g) => g.picks), M = scaleOf(picks);
  const st = gameState(gameId), g = S.games.get(gameId) || S.liveGames.get(gameId), upd = S.liveGames.get(gameId)?.updated;
  const mins = upd ? Math.max(0, Math.round((Date.now() - Date.parse(upd)) / 60000)) : null;
  const nb = (n) => `${n} bet${n === 1 ? "" : "s"}`;
  const pill = { won: `<span class="pill pos">✓ in</span>`, lost: `<span class="pill neg">✗ lost</span>`, push: `<span class="pill">push</span>`, off: `<span class="pill">not needed</span>` };
  const need = (o) => `${esc(o.name)} ${o.state === "won" ? `<b class="pos">✓</b>` : o.state === "lost" ? `<b class="neg">✗</b>` : o.state === "push" ? "(push)" : `<span class="num">${prob(o.p)}</span>`}${o.here ? "" : ` <span class="muted">(${esc(gameName(o.gameId) || "another game")})</span>`}`;
  const betLine = (x, extra) => { const r = x.row, b = r.b;
    return `<div class="pj-gb"><span class="pj-ven">${bookLogo(b.venue || "any", b.venueName || b.venue || "", 24)}</span>
      <span class="pj-rn"><b class="ellip">${esc(b.label || b.selection || "")}</b><span class="tiny muted ellip">${[b.am != null ? `<b class="num">${esc(oddsTxt(b.am))}</b>` : "", `${money(b.stake)} to win ${money(r.win)}`, b.venueName ? esc(b.venueName) : ""].filter(Boolean).join(" · ")}</span>
        ${x.others ? `<span class="tiny pj-also">${x.others.length ? `also needs: ${x.others.map(need).join(" · ")}` : `<span class="muted">on its own</span>`}</span>` : ""}</span>
      <span class="pj-rc">${extra}</span></div>`; };
  // where the pick stands: once the game is on (or the leg is decided); before it the header's start time says it all
  const stand = (u) => { const pg = progress(u.leg, u.src); return st || u.src.src === "final" || /est\.|expected/.test(pg.text) ? `<span class="pj-tpg">${progressHtml(pg)}</span>` : ""; };
  const groupRow = (u, inGroup) => { const same = u.best - u.worst < 0.005;
    const kind = u.locked ? `<span class="pill s">locked</span>` : u.worst >= -0.005 ? `<span class="pill s">no loss</span>` : `<span class="pill">not locked</span>`;
    const also = u.also.map((r) => ` · <b class="num ${tone(r.pay)}">${sg(r.pay)}</b> if it lands ${esc(r.label)} (${r.p < 0.005 ? "<1%" : prob(r.p)})`).join("");
    return `<details class="pj-row pj-grp ${inGroup ? "nov" : ""} ${u.worst >= -0.005 ? "tk-pos" : "tk-mid"}" data-pjr="${esc(u.key)}" ${OPEN_ROW.has(u.key) ? "open" : ""}><summary>
        ${inGroup ? "" : `<span class="pj-ven">${legImg(u.leg, 28)}</span>`}
        <span class="pj-rn"><b class="ellip">${esc(u.name)}</b><span class="tiny muted ellip">${nb(u.rows.length)} on the same number · ${money(u.staked)} staked</span></span>
        <span class="pj-rc">${kind}</span>${stand(u)}
        ${u.locked ? `<span class="pj-sw one"><span><b class="num ${tone(u.worst)}">${sg(u.worst)}</b>${same ? " either way" : ` to <b class="num ${tone(u.best)}">${sg(u.best)}</b>`}<span class="muted">${also}</span></span></span>`
          : `<span class="pj-sw"><span class="num ${tone(u.worst)}">${sg(u.worst)}</span>${swBar(u, M)}<span class="num ${tone(u.best)}">${sg(u.best)}</span><span class="pj-rev">exp. <b class="num ${tone(u.ev)}">${sg(u.ev)}</b></span></span>${also ? `<span class="pj-sw one tiny muted"><span>also${also}</span></span>` : ""}`}</summary>
      <div class="pj-body"><div class="pj-lr">${u.regions.map((r) => `<span class="pj-lc"><span class="tiny muted">${esc(r.label)} · ${prob(r.p)}</span><b class="num ${r.pay >= 0 ? "pos" : "neg"}">${fmt(r.pay)}</b></span>`).join("")}</div>
        ${u.rows.map((r) => betLine({ row: r, others: null }, "")).join("")}</div></details>`; };
  const pickRow = (u, inGroup) => { if (u.kind === "group") return groupRow(u, inGroup);
    const open = u.state === "open", cls = u.state === "won" ? "pos" : u.state === "lost" ? "neg" : open ? (u.p >= 0.6 ? "pos" : u.p <= 0.35 ? "neg" : "mid") : "";
    const was = u.leg.fair ?? null, more = u.deadN ? ` · ${nb(u.deadN)} already lost on another leg` : "";
    const sub = u.n ? `in ${nb(u.n)} · ${money(u.staked)} staked${more}` : `its ${nb(u.deadN)} already lost on another leg`;
    const riding = open ? `<span class="pj-sw"><span class="num ${tone(u.worst)}">${sg(u.worst)}</span>${swBar(u, M)}<span class="num ${tone(u.best)}">${sg(u.best)}</span><span class="pj-rev">exp. <b class="num ${tone(u.ev)}">${sg(u.ev)}</b></span></span>`
      : u.n ? `<span class="pj-sw one tiny muted"><span>${u.state === "lost" ? `lost with it: <b class="num neg">${sg(u.ev)}</b>` : `${u.n === 1 ? "its bet is" : "its bets are"} worth <b class="num ${tone(u.ev)}">${sg(u.ev)}</b> now`}</span></span>` : "";
    return `<details class="pj-row ${inGroup ? "nov" : ""} ${cls ? `tk-${cls}` : ""}" data-pjr="${esc(u.key)}" ${OPEN_ROW.has(u.key) ? "open" : ""}><summary>
        ${inGroup ? "" : `<span class="pj-ven">${legImg(u.leg, 28)}</span>`}
        <span class="pj-rn"><b class="ellip">${esc(u.name)}</b><span class="tiny muted ellip">${sub}</span></span>
        <span class="pj-rc" title="chance now${was != null ? ` (was ${prob(was)})` : ""}">${open ? ring(u.p, was, cls) : pill[u.state] || ""}</span>
        ${stand(u)}${riding}</summary>
      <div class="pj-body">${open ? `<div class="tiny muted">If it misses ${u.n === 1 ? "this bet loses" : "these bets lose"} <b class="num neg">${sg(u.worst)}</b>. If it hits ${u.n === 1 ? "it is" : "they are"} worth <b class="num ${tone(u.best)}">${sg(u.best)}</b> on average, and <b class="num pos">${sg(u.top)}</b> if every other leg lands too.</div>` : ""}
        ${u.bets.map((x) => betLine(x, open ? `<span class="tiny muted">rides on it</span><b class="num">${sg(x.swing).replace(/^\+/, "")}</b>` : `<span class="tiny muted">${u.state === "lost" ? "lost" : "worth now"}</span><b class="num ${tone(x.hit)}">${sg(x.hit)}</b>`)).join("")}
        ${u.dead.map((x) => betLine(x, `<span class="tiny muted">already lost</span><b class="num neg">${sg(x.row.lose)}</b>`)).join("")}</div></details>`; };
  const head = (grp) => { const game = grp.key === "", n = grp.picks.length;
    return `<div class="pj-sec"><div class="h pj-th">${game ? "" : legImg(grp.leg, 30)}<b>${esc(grp.name)}</b><span class="tiny muted">${n} pick${n === 1 ? "" : "s"}${grp.swing > 0.005 ? ` · ${money(grp.swing)} riding` : ""}</span></div></div>`; };
  const c = T.count, tally = [[c.open, "open"], [c.won, "in"], [c.lost, "lost"], [c.push, "push"], [c.off, "not needed"]].filter(([n]) => n).map(([n, t]) => `${n} ${t}`).join(" · ");
  return `<div class="card col pj pj-track" style="gap:12px">
    <div class="row" style="justify-content:space-between;flex-wrap:wrap;gap:6px"><b>Your picks in this game</b>
      <span class="tiny muted">${st ? `<span class="pill live">● live</span> <b class="num">${st.away?.score ?? ""}–${st.home?.score ?? ""}</b> ${esc(sitText(st, g?.league))}` : g?.commence ? `starts ${fmtTime(g.commence)}` : ""}${mins != null ? ` · <span class="${mins > 5 ? "neg" : ""}">updated ${mins < 1 ? "just now" : `${mins} min ago`}</span>` : ""}</span></div>
    <div class="pj-top">
      <div class="pj-big"><div class="k">Projected</div><div class="v ${s.ev >= 0 ? "pos" : "neg"}">${fmt(s.ev)}</div><div class="s">on ${nb(T.nBets)} with a pick here${T.across ? ` · ${T.across} also need${T.across === 1 ? "s" : ""} another game` : ""}</div></div>
      <div class="pj-big"><div class="k">Worst to best</div><div class="v" style="font-size:18px"><span class="${tone(s.worst)}">${fmt(s.worst)}</span> <span class="muted">to</span> <span class="${tone(s.best)}">${fmt(s.best)}</span></div><div class="s">across those bets</div></div>
      <div class="pj-big"><div class="k">Picks</div><div class="v">${picks.length}</div><div class="s">${tally}</div></div>
    </div>
    <div class="col" style="gap:8px">${T.groups.map((grp) => `${head(grp)}${grp.picks.map((u) => pickRow(u, grp.key !== "")).join("")}`).join("")}</div>
    <div class="tiny muted">Each pick shows where it stands now (the tick on its bar is the line, the dot the projected finish) and its chance in the ring. The bar under it runs from what its bets lose if it misses to what they are worth if it hits; a parlay counts under each of its legs. Tap a pick for the bets it is in and what each still needs. <a href="#/ledger/bets">All open bets ›</a></div>
  </div>`;
}
