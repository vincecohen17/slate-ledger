// Fast prices (engine fastbooks.py -> RTDB pre/fast) laid over the board, and bet-slip links from a venue's own ids.
// No imports: Node tests load it.

// the engine's key for an edge (fastbooks.key)
export const fastKey = (e) => [e.gameId || "", e.market || "", e.side ?? "", e.point ?? "", e.player || "", e.book || ""].join("|");

// use a fast read only while it is newer than the board it patches and under 3 minutes old
export const fastOk = (fast, boardAt, now = Date.now()) => !!(fast && fast.q && fast.at) && now - Date.parse(fast.at) < 180000 &&
  (!boardAt || Date.parse(fast.at) > Date.parse(boardAt));

const MIN_EDGE = 0.005;
export function applyEdges(edges, fast) {
  const q = fast?.q || {}, out = [];
  for (const e of edges || []) {
    const f = q[fastKey(e)];
    if (f === undefined) { out.push(e); continue; }
    if (!f || (f.e != null && f.e < MIN_EDGE)) continue;            // the venue no longer offers it, or the price caught up
    out.push({ ...e, am: f.am, cost: f.c, edge: f.e ?? e.edge, ev: f.ev ?? e.ev, avail: f.av ?? e.avail, fastAt: fast.at, was: { am: e.am, edge: e.edge } });
  }
  return out;
}

// arbs are re-split and re-sized from the legs' prices now; one that stopped paying, or lost a leg, leaves the list
export function applyOpps(opps, fast) {
  const q = fast?.q || {}, out = [];
  for (const o of opps || []) {
    const fs = (o.legs || []).map((_, i) => (o.key ? q[`${o.key}#${i}`] : undefined));
    if (fs.every((f) => f === undefined)) { out.push(o); continue; }
    if (fs.some((f) => f === 0)) continue;
    const legs = o.legs.map((l, i) => (fs[i] ? { ...l, am: fs[i].am, dec: +(1 / fs[i].c).toFixed(4), avail: fs[i].av ?? l.avail, age: 0, direct: true } : l));
    const n = { ...o, legs, fastAt: fast.at };
    if (o.kind === "arb") {
      const c = legs.map((l) => 1 / l.dec), S = c.reduce((a, b) => a + b, 0);
      if (S >= 0.9995) continue;
      n.profit = +(1 / S - 1).toFixed(4);
      n.stakes = c.map((x) => +(x / S).toFixed(4));
      const caps = legs.map((l, i) => (l.avail != null ? l.avail / c[i] : null)).filter((x) => x != null);
      if (caps.length) { const mp = Math.min(...caps); n.maxPay = +mp.toFixed(2); n.maxStake = +(mp * S).toFixed(2); n.maxProfit = +(mp * (1 - S)).toFixed(2); n.thin = mp * S < 50; }
    }
    out.push(n);
  }
  return out;
}

// A link that opens the venue with this exact bet in its slip, or null when the venue only has a game page.
// x: an edge or an arb leg (book + the ids the engine carries: Novig nid, ProphetX lid, Kalshi kt + its game page vl,
// PrizePicks pp = its projection, side and line). phone: true on a phone, where ProphetX needs its app link (PX_APP).
export const PX_APP = "https://prophetx.onelink.me/E5Yi";      // ProphetX's own app-link service: opens its phone app with the pick in the slip (Vince's test, Dec 17); on a computer it only lands on the home page
export const NV_APP = "https://go.novig.co/JHQQ";             // Novig's app-link service: deep_link_value = the web link's path (Vince's test B, Dec 17)
export function slipLink(x, stake, phone) {
  if (!x) return null;
  if (x.book === "novig" && x.nid) {
    const path = `events/${x.nid}/oddsapi/${stake > 0 ? +(+stake).toFixed(2) : 0}`;
    return phone ? `${NV_APP}?deep_link_value=${encodeURIComponent(path)}` : `https://novig.com/${path}`;
  }
  if (x.book === "prophetx" && x.lid) return `${phone ? PX_APP : "https://www.prophetx.co/"}?action=addtobetslip&lineID=${x.lid}&currency=cash`;
  if (x.book === "prizepicks" && x.pp) return `https://app.prizepicks.com/?projections=${x.pp}`;      // adds the pick to its entry
  if (x.book === "kalshi" && x.kt && x.vl) {
    const [ticker, side] = x.kt.split(":"), event = ticker.split("-").slice(0, -1).join("-"), series = ticker.split("-")[0];
    const slug = x.vl.split("?")[0].split("/markets/")[1]?.split("/")[1];
    return slug && event ? `https://kalshi.com/markets/${series}/${slug}/${event}?marketTicker=${ticker}&orderSide=${side || "yes"}` : null;
  }
  return null;
}

// What openBtn needs for one side of a live (or any) line: the best venue at your venues, its own ids off that venue's quote
// on the line, and its page for the game. null when no venue prices the side.
export function liveRef(line, o, links) {
  const best = line?.bestVenue?.[o];
  if (!best) return null;
  const pe = (line.quotes || []).find((q) => q.book === best.book)?.prices?.[o] || {};
  const out = { book: best.book, bookName: best.name };
  for (const k of ["kt", "nid", "lid", "pm", "pp"]) if (pe[k]) out[k] = pe[k];
  out.vl = links?.[best.book] || null;
  return out;
}

// An arb leg's own expected value at our fair (its all-in price against the sharp no-vig chance), or null without a fair.
export const legEv = (l) => (l && l.fair != null && l.dec ? l.fair * l.dec - 1 : null);
// The one leg that carries the value: its EV is 2%+ and no other leg's is. -1 when both or neither do.
export function valueLeg(legs, min = 0.02) {
  const hot = (legs || []).map(legEv).map((v, i) => (v != null && v >= min ? i : -1)).filter((i) => i >= 0);
  return hot.length === 1 ? hot[0] : -1;
}
