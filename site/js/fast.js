// Fast prices (engine fastbooks.py -> RTDB pre/fast) laid over the board, and bet-slip links from a venue's own ids.
// No imports: Node tests load it.

// the engine's key for an edge (fastbooks.key)
export const fastKey = (e) => [e.gameId || "", e.market || "", e.side ?? "", e.point ?? "", e.player || "", e.book || ""].join("|");

// use a fast read only while it is newer than the board it patches and under 3 minutes old
export const fastOk = (fast, boardAt, now = Date.now()) => !!(fast && fast.q && fast.at) && now - Date.parse(fast.at) < 180000 &&
  (!boardAt || Date.parse(fast.at) > Date.parse(boardAt));

const MIN_EDGE = 0.005;
// The takes piece (pre/takes): the watcher's read of every exchange take with the book behind it, published apart while another
// writer keeps the main prices. Laid over the fast read: a take the main read prices the same gets its book; one it moved on keeps
// the newer price and no book; one it does not price at all is priced from the takes piece. Returns fast itself when nothing applies.
export function mergeTakes(fast, takes, now = Date.now(), maxMs = 180000) {
  if (!fast || !fast.q || !takes || !takes.q || !takes.at || now - Date.parse(takes.at) > maxMs) return fast;
  const q = { ...fast.q };
  for (const [k, t] of Object.entries(takes.q)) {
    const f = q[k];
    if (f === undefined) q[k] = t;
    else if (f && t && t.lv && Math.abs(f.c - (t.t0 ?? t.c)) < 0.0006)       // the same book (t0: its raw top, where dust was folded away)
      q[k] = t.t0 != null ? { ...t } : { ...f, av: t.av ?? f.av, lv: t.lv };
  }
  return { ...fast, q };
}
export function applyEdges(edges, fast) {
  const q = fast?.q || {}, out = [];
  for (const e of edges || []) {
    const f = q[fastKey(e)];
    if (f === undefined) { out.push(e); continue; }
    if (!f || (f.e != null && f.e < MIN_EDGE)) continue;            // the venue no longer offers it, or the price caught up
    if (f.lv && f.lv.reduce((s, l) => s + l[1], 0) < 1) continue;   // its book was read and holds under a dollar: not a bet (Dec 27)
    out.push({ ...e, am: f.am, cost: f.c, edge: f.e ?? e.edge, ev: f.ev ?? e.ev, avail: f.av ?? e.avail, ...(f.lv ? { lv: f.lv } : {}), fastAt: fast.at, was: { am: e.am, edge: e.edge } });     // lv: the book's next prices, where the pass read them (Live takes)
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
    // "Polymarket US size not read yet" (engine opps.unsized): the fast read has that leg's book now. With its dollars known the
    // doubt goes; no other doubt and real size = confirmed. Too little there stays unconfirmed and says how much (Dec 27)
    const unread = (w) => w.startsWith("Polymarket US size not read");
    if ((o.why || []).some(unread) && legs.every((l) => l.book !== "polymarket_us" || l.avail != null)) {
      const pm = legs.filter((l) => l.book === "polymarket_us"), least = Math.min(...pm.map((l) => l.avail));
      n.why = o.why.filter((w) => !unread(w));
      if (n.thin || least < 25) n.why = [`${pm[0].name || "Polymarket US"} holds $${Math.round(least)} at this price`, ...n.why];
      else if (!n.why.length) n.confirmed = true;
      n.thin = !!n.thin;
    }
    out.push(n);
  }
  return out;
}

// The minute scan's finds (engine arbscan.py -> RTDB pre/arbfast) as arbs the cards can draw, split, open and log. Only a read under
// two minutes old, games not started, and pairs the board does not already list (the board's copy is re-priced by applyOpps).
// The exchange leg was read from its own book at o.at (age 0); a sportsbook leg's price is the last pull's, so the card says to
// check it first (the phone alert only goes out after that leg is re-read).
const pairSig = (o) => [o.gameId || "", o.market || "", o.point == null ? "" : Math.abs(o.point), o.player || "", (o.legs || []).map((l) => l.book).sort().join("+")].join("|");
export function scanOpps(af, opps, now = Date.now(), maxAgeMs = 120000) {
  if (!af || !af.at || !Array.isArray(af.arbs) || now - Date.parse(af.at) > maxAgeMs) return [];
  const have = new Set((opps || []).filter((o) => o.kind === "arb").map(pairSig));
  const out = [];
  for (const a of af.arbs) {
    if (!(Date.parse(a.commence) > now) || have.has(pairSig(a)) || (a.legs || []).length !== 2 || a.legs.some((l) => !(l.dec > 1))) continue;
    const c = a.legs.map((l) => 1 / l.dec), S = c[0] + c[1];
    if (S >= 0.9995) continue;
    const fresh = (l, i) => !!l.own || (!!l.exch && (a.both || i === 0));     // own: Bovada's price read off its own page that pass (Dec 23)
    const caps = a.legs.map((l, i) => (l.avail != null ? l.avail / c[i] : null)).filter((x) => x != null);
    const mp = caps.length ? Math.min(...caps) : null;
    const old = a.legs.filter((l, i) => !fresh(l, i));
    out.push({ ...a, key: null, scan: true, confirmed: true, profit: +(1 / S - 1).toFixed(4), stakes: c.map((x) => +(x / S).toFixed(4)),
      legs: a.legs.map((l, i) => ({ ...l, age: fresh(l, i) ? 0 : null, ...(fresh(l, i) && l.exch ? { direct: true } : {}) })),
      ...(mp != null ? { maxPay: +mp.toFixed(2), maxStake: +(mp * S).toFixed(2), maxProfit: +(mp * (1 - S)).toFixed(2), thin: mp * S < 50 } : {}),
      why: old.length ? [`${old.map((l) => l.name).join(" and ")}'s price is from the last full pull: check it in the app before placing either side`] : [] });
  }
  return out.sort((x, y) => y.profit - x.profit);
}

// An arb whose only doubt is "market on the move" and that passed its live re-check is confirmed (engine alerts.py sends it,
// Dec 23): a moving market is when an arb opens, and both prices were just read. The reason stays on the card.
export const liftMoving = (opps) => (opps || []).map((o) => (!o.confirmed && o.verified?.ok && (o.why || []).length
  && o.why.every((w) => w.startsWith("market on the move")) ? { ...o, confirmed: true, moving: true } : o));

// The arb list with the scan's finds in it. Arbs the watcher re-checked and alerted (pre/arbsent, sent.items) come first with their
// re-check, in place of the board's own copy of the pair, while the scan still sees them crossing (or for 90 s after the check);
// then the scan's other finds the board does not list; then the board's.
export function scanMerge(af, opps, now = Date.now(), sent = null, maxAgeMs = 120000) {
  const fresh = !!(af && af.at && Array.isArray(af.arbs) && now - Date.parse(af.at) <= maxAgeMs);
  const cur = new Map(fresh ? af.arbs.map((a) => [a.k, a]) : []);
  const hot = [], sigs = new Set();
  for (const h of sent?.items || []) {
    const at = Date.parse(h.verified?.at || 0), a = cur.get(h.k);
    if (!(Date.parse(h.commence) > now) || now - at > 600000 || !(a || now - at < 90000) || sigs.has(pairSig(h))) continue;
    const legs = [{ ...(a ? a.legs[0] : h.legs[0]), age: 0, direct: true }, a && a.both ? { ...a.legs[1], age: 0, direct: true } : { ...h.legs[1], age: 0 }];
    const c = legs.map((l) => 1 / l.dec), S = c[0] + c[1];
    if (S >= 0.9995) continue;
    const caps = legs.map((l, i) => (l.avail != null ? l.avail / c[i] : null)).filter((x) => x != null), mp = caps.length ? Math.min(...caps) : null;
    sigs.add(pairSig(h));
    hot.push({ ...h, key: null, scan: true, confirmed: true, at: a ? a.at : h.verified.at, legs, profit: +(1 / S - 1).toFixed(4), stakes: c.map((x) => +(x / S).toFixed(4)), why: [],
      ...(mp != null ? { maxPay: +mp.toFixed(2), maxStake: +(mp * S).toFixed(2), maxProfit: +(mp * (1 - S)).toFixed(2), thin: mp * S < 50 } : {}) });
  }
  const board = (opps || []).filter((o) => !(o.kind === "arb" && sigs.has(pairSig(o))));
  const rest = scanOpps(af, board, now, maxAgeMs).filter((o) => !sigs.has(pairSig(o)));
  return hot.length || rest.length ? [...hot, ...rest, ...board] : board;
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
// what a passed re-check actually read (Dec 25): a sportsbook leg priced from the book's own page says so; one priced from
// the feed's copy says to check it, because that copy can be minutes behind the book while its time says just read
export function verNote(o) {
  const L = (o && o.verified && o.verified.legs) || [], legs = (o && o.legs) || [];
  const own = legs.filter((l, i) => L[i] && L[i].own).map((l) => l.name);
  const feed = legs.filter((l, i) => !l.exch && L[i] && !L[i].own).map((l) => l.name);
  return { own, feed, text: [own.length ? `${own.join(" and ")} read from its own page` : "",
    feed.length ? `${feed.join(" and ")}'s price is the feed's copy, which can lag: check it in the app first` : ""].filter(Boolean).join(". ") };
}

// where a leg sits in the sportsbook's own menu, as its page names it (Dec 25: Bovada lists the same bet in two markets at
// two prices, so the card has to say which one): "Passing Props › Alternate Passing Touchdowns - Josh Allen (BUF) › To Record 2+ ..."
export const bookWhere = (l) => (l && l.bvm ? [l.bvg, l.bvm, l.bvo].filter(Boolean).join(" \u203a ") : "");

export const legEv = (l) => (l && l.fair != null && l.dec ? l.fair * l.dec - 1 : null);
// The one leg that carries the value: its EV is 2%+ and no other leg's is. -1 when both or neither do.
export function valueLeg(legs, min = 0.02) {
  const hot = (legs || []).map(legEv).map((v, i) => (v != null && v >= min ? i : -1)).filter((i) => i >= 0);
  return hot.length === 1 ? hot[0] : -1;
}
