"""Each exchange's own top of book, read once a run (Dec 17), and laid over the odds feed's prices. READ-ONLY.

The feed's exchange prices can be minutes old and its sizes are thin on detail. The exchanges themselves answer in a few
calls: Kalshi GET /markets?tickers= (100 markets a call: best bid / ask and their sizes), Novig GET /v3/catalog/markets
(every market's best bid an outcome; the ask on a side = 1 - the other side's bid), ProphetX get_multiple_markets (60 games
a call: each side's ladder). The feed still tells us WHICH market each line is (its links carry the venue's own ids), so a
market the feed has never shown is not here.

overlay(): for every Kalshi / Novig / ProphetX quote on the board with a venue id, the price a taker pays and the dollars on
offer are replaced with the venue's own (price entry src "direct", quote direct: true, updated now), and a side the venue
no longer offers is dropped. Edges, take orders, arbs and middles then run on real prices and real size. The fair is not
recomputed from the overlay (the consensus keeps the feed's quotes): a small lag on a 1.5-2 weight book.
Shadow orders (shadow.py) read the same Books.
"""
import time
from datetime import timedelta

import build
import config as C
import kalshi
import novig
import polydepth
import prophetx

VENUES = ("kalshi", "novig", "prophetx", "polymarket_us")
KALSHI_BUDGET_S = 40      # seconds for Kalshi's /markets?tickers= reads (100 a call, ~0.45 s each; ~8k tickers on a full board)
PM_KEEP = ("slug", "question", "sportsMarketType", "sportsMarketTypeV2", "line", "bestBidQuote", "bestAskQuote", "status", "active", "closed")
POLY_DIRECT = True           # on again Dec 17 evening: the read costs its 20 s budget and nothing else (the slow run that day was GitHub's queue)
PM_GAP = 0.25               # seconds between gateway calls (Dec 17 probe: 20 event calls a quarter second apart, no 429)
PM_OFF = 0.12               # a direct Polymarket price this far from the feed's is taken as a wrong match, not a move
NOVIG_QTY = 0.01            # Novig qty -> $1 contracts (checked against the feed's dollars on offer, Dec 17)


def _f(x, d=0.0):
    try:
        return float(x)
    except Exception:
        return d


def _tail(link):
    return (link or "").split("?")[0].rstrip("/").split("/")[-1]


# ---- the book behind a price (Live takes, Dec 27): [(implied price a taker pays, $1 contracts on offer there)], best price first
DEPTH_LV = 15           # deep enough to reach the real money behind a few cents of dust (Polymarket)
DEPTH_CAP = {"kalshi": 25, "novig": 12, "polymarket_us": 80}      # book calls a venue a pass (the rest come round next pass)


def kalshi_levels(book, yes):
    """kalshi.book(): resting bids a side, ascending. Buying YES hits the NO bids (price 1 - bid), best first"""
    bids = (book or {}).get("no" if yes else "yes") or []
    return [(round(1 - p, 4), q) for p, q in reversed(bids) if 0 < p < 1 and q > 0]


def novig_levels(book, opp_oid):
    """Novig's /book: resting bids an outcome. Taking a side hits the other outcome's bids; orders at one price are summed"""
    at = {}
    for o in ((book or {}).get("orders") or {}).get(opp_oid) or []:
        try:
            p, q = float(o["price"]), float(o.get("qty") or 0)
        except Exception:
            continue
        if 0 < p < 1 and q > 0:
            at[p] = at.get(p, 0.0) + q
    return [(round(1 - p, 4), round(q * NOVIG_QTY, 4)) for p, q in sorted(at.items(), reverse=True)]


def poly_levels(book, long):
    """Polymarket's /book marketData: the long side is bought at the offers, the short side at 1 - the bids"""
    out = []
    for o in (book or {}).get("offers" if long else "bids") or []:
        try:
            p, q = float(o["px"]["value"]), float(o["qty"])
        except Exception:
            continue
        p = p if long else round(1 - p, 4)
        if 0 < p < 1 and q > 0:
            out.append((p, q))
    return sorted(out)


class Books:
    def __init__(self):
        self.k, self.n, self.nmid, self.nvol, self.px, self.px_ev = {}, {}, {}, {}, {}, set()
        self.n_seen = set()
        self.pm_ev, self.pmk = {}, {}            # Polymarket US: event slug -> its markets, market slug -> market (slimmed)
        self.ok = {v: False for v in VENUES}
        self.calls = {v: 0 for v in VENUES}
        self.secs = {v: 0.0 for v in VENUES}

    # ---- loading
    def load_kalshi(self, tickers, budget=None):
        """tickers in the order given (the caller puts the soonest games first), each once, until the budget runs out"""
        budget = KALSHI_BUDGET_S if budget is None else budget
        t0, tickers = time.time(), list(dict.fromkeys(tickers))
        for i in range(0, len(tickers), 100):
            if time.time() - t0 > budget:
                break
            d = kalshi.get("/markets", {"tickers": ",".join(tickers[i:i + 100]), "limit": 1000})
            self.calls["kalshi"] += 1
            for m in (d.get("markets") or []) if isinstance(d, dict) else []:
                if m.get("ticker"):
                    self.k[m["ticker"]] = m
        self.ok["kalshi"], self.secs["kalshi"] = bool(self.k), round(time.time() - t0, 1)

    def _novig_items(self, items):
        for m in items or []:
            for o in m.get("outcomes") or []:
                oid = o.get("outcomeId")
                if not oid:
                    continue
                self.n_seen.add(oid)
                self.nmid[oid], self.nvol[oid] = m.get("marketId"), m.get("volume")
                b = o.get("bid") or {}
                if b.get("price") is not None:
                    self.n[oid] = (_f(b["price"]), _f(b.get("qty")) * NOVIG_QTY)

    def load_novig(self, now, event_ids, hours=50, budget=25, window=True):
        """window=False (the live run: a few games in play, which the start-time window would miss): game by game only"""
        if not novig.have_key():
            return
        t0, after, pages = time.time(), None, 0
        lo, hi = int((now - timedelta(hours=1)).timestamp() * 1000), int((now + timedelta(hours=hours)).timestamp() * 1000)
        while window and pages < 8 and time.time() - t0 < budget:          # everything starting in the window, 5,000 markets a page
            d = novig.get("/v3/catalog/markets", {"startsAfter": lo, "startsBefore": hi, "limit": 5000, "after": after}, timeout=20)
            self.calls["novig"] += 1
            pages += 1
            if not isinstance(d, dict) or d.get("_error"):
                break
            self._novig_items(d.get("items"))
            after = d.get("next")
            if not after or not d.get("items"):
                break
        if len(self.n_seen) < 100 and not novig.STATE["stop"]:          # the window read gave nothing useful: game by game instead
            for eid in list(dict.fromkeys(event_ids))[:90]:
                if time.time() - t0 > budget or novig.STATE["stop"]:
                    break
                d = novig.get("/v3/catalog/markets", {"event": eid, "limit": 2000})
                self.calls["novig"] += 1
                self._novig_items(d.get("items") if isinstance(d, dict) else None)
                time.sleep(0.08)
        self.ok["novig"], self.secs["novig"] = bool(self.n_seen), round(time.time() - t0, 1)

    def load_prophetx(self, event_ids, budget=20):
        if not prophetx.mode():
            return
        t0, ids = time.time(), list(dict.fromkeys(event_ids))
        for i in range(0, len(ids), 60):
            if time.time() - t0 > budget:
                break
            mk = prophetx.markets_many(ids[i:i + 60])
            self.calls["prophetx"] += 1
            if mk is None:
                continue
            self.px_ev.update(ids[i:i + 60])
            self.px.update(prophetx.ladders(mk))
        self.ok["prophetx"], self.secs["prophetx"] = bool(self.px), round(time.time() - t0, 1)

    # Polymarket US (Dec 17): its gateway needs no key. One event call carries every market of a game with its best bid
    # and ask (a 764-market NBA game in one response); the many-markets call re-reads chosen markets by slug (40 a call).
    # No size in either: the dollars on offer stay the feed's (main lines) or come from polydepth's book reads.
    @staticmethod
    def _pm_slim(m):
        out = {k: m.get(k) for k in PM_KEEP}
        out["marketSides"] = [{"team": {"name": (x.get("team") or {}).get("name")}, "description": x.get("description"), "long": x.get("long")}
                              for x in m.get("marketSides") or []]
        return out

    def _pm_get(self, path):
        import json
        import urllib.error
        import urllib.request
        w = getattr(self, "_pm_last", 0.0) + PM_GAP - time.time()
        if w > 0:
            time.sleep(w)
        self._pm_last = time.time()
        self.calls["polymarket_us"] += 1
        try:
            with urllib.request.urlopen(urllib.request.Request(polydepth.GW + path, headers=polydepth.UA), timeout=15) as r:
                return json.loads(r.read().decode() or "null")
        except urllib.error.HTTPError as e:
            if e.code == 429:
                self._pm_stop = True
            return None
        except Exception:
            return None

    def load_polymarket_events(self, slugs, budget=20):
        t0 = time.time()
        for sl in list(dict.fromkeys(slugs)):
            if time.time() - t0 > budget or getattr(self, "_pm_stop", False):
                break
            body = self._pm_get(f"/v1/events/slug/{sl}") or {}
            evs = body.get("events") or ([body["event"]] if body.get("event") else [])
            if not evs:
                continue
            mk = [self._pm_slim(m) for m in evs[0].get("markets") or [] if m.get("slug")]
            self.pm_ev[sl] = mk
            self.pmk.update({m["slug"]: m for m in mk})
        self.ok["polymarket_us"], self.secs["polymarket_us"] = bool(self.pmk), round(time.time() - t0, 1)

    def load_polymarket_markets(self, mslugs, budget=10):
        import urllib.parse
        t0, ms = time.time(), sorted(set(mslugs))
        for i in range(0, len(ms), 40):
            if time.time() - t0 > budget or getattr(self, "_pm_stop", False):
                break
            body = self._pm_get("/v1/markets?limit=100&" + "&".join("slug=" + urllib.parse.quote(x) for x in ms[i:i + 40]))
            for m in (body.get("markets") or []) if isinstance(body, dict) else []:
                if m.get("slug"):
                    self.pmk[m["slug"]] = self._pm_slim(m)
        self.ok["polymarket_us"], self.secs["polymarket_us"] = bool(self.pmk), round(time.time() - t0, 1)

    def pm_stamp(self, d, r):
        """put each Polymarket price's own market on it (pe['pm'] = '<market slug>:long|short'), matched once from the game's
        event (polydepth.find): the fast loop and the shadow orders then re-read that market without matching anything"""
        mk = self.pm_ev.get(_tail((d.get("links") or {}).get("polymarket_us")))
        if not mk:
            return
        market = r.get("market") or d.get("market")
        for q in r.get("quotes") or []:
            if q.get("book") != "polymarket_us":
                continue
            for o, pe in (q.get("prices") or {}).items():
                if pe.get("pm"):
                    continue
                pt = r.get("point")
                if pt is not None and "spreads" in (market or "") and o == d.get("away"):
                    pt = -pt
                m, long = polydepth.find(mk, {"market": market, "side": o, "point": pt, "team": r.get("team")}, r.get("player"))
                if m:
                    pe["pm"] = f"{m['slug']}:{'long' if long else 'short'}"


    def load_depth(self, rows, budget=15, fetch=None, gap=0.08, skip=()):
        """the book behind fast-source rows (the ones a taker would act on), in the order given: {row key: [(price, $1 contracts)]}
        best first, up to DEPTH_LV levels. ProphetX's ladder is in its bulk read already; Kalshi, Novig and Polymarket take one
        call a market, until the budget runs out. A row is left out when its book can't be read or holds nothing (say nothing).
        fetch = {venue: fn(market id) -> its book} (the tests hand in their own)"""
        fetch = fetch or {"kalshi": lambda t: kalshi.book(t, DEPTH_LV * 2),
                          "novig": lambda mid: novig.get(f"/v3/catalog/markets/{mid}/book"),
                          "polymarket_us": lambda slug: (self._pm_get(f"/v1/markets/{slug}/book") or {}).get("marketData")}
        out, seen, t0 = {}, {}, time.time()
        self.depth_tried = set()
        for r in rows:
            v, k = r.get("v"), r.get("k")
            if v in skip or not self.ok.get(v):
                continue
            if v == "prophetx":
                lv = (self.px.get(r.get("lid")) or {}).get("lv") if r.get("eid") in self.px_ev else None
                self.depth_tried.add(k)
                lv = [(p, q) for p, q in (lv or [])[:DEPTH_LV] if 0 < p < 1 and q > 0]
                if lv:
                    out[k] = lv
                continue
            if v == "kalshi" and r.get("kt"):
                mid, side = r["kt"].rsplit(":", 1)
                lev = lambda b: kalshi_levels(b, side == "yes")
            elif v == "novig" and r.get("onid") and (self.nmid.get(r["onid"]) or self.nmid.get(r.get("nid"))):
                mid, opp = self.nmid.get(r["onid"]) or self.nmid.get(r.get("nid")), r["onid"]
                lev = lambda b: novig_levels(b if isinstance(b, dict) and not b.get("_error") else None, opp)
            elif v == "polymarket_us" and r.get("pm"):
                mid, side = r["pm"].rsplit(":", 1)
                lev = lambda b: poly_levels(b, side == "long")
            else:
                continue
            if (v, mid) not in seen:
                if len([1 for x in seen if x[0] == v]) >= DEPTH_CAP.get(v, 25) or time.time() - t0 >= budget or (v == "novig" and novig.STATE.get("stop")) or (v == "polymarket_us" and getattr(self, "_pm_stop", False)):
                    continue
                try:
                    seen[(v, mid)] = fetch[v](mid)
                except Exception:
                    seen[(v, mid)] = None
                if v != "polymarket_us":
                    self.calls[v] += 1
                    if gap:
                        time.sleep(gap)
            self.depth_tried.add(k)
            lv = lev(seen[(v, mid)])[:DEPTH_LV]
            if lv:
                out[k] = lv
        return out

    @staticmethod
    def _pm_px(m, long):
        """(best bid, best ask) of one side of a Polymarket market; the short side is the long side mirrored"""
        if not m or m.get("closed") or m.get("active") is False or (m.get("status") or "MARKET_STATUS_OPEN") != "MARKET_STATUS_OPEN":
            return None
        bid, ask = _f((m.get("bestBidQuote") or {}).get("value")), _f((m.get("bestAskQuote") or {}).get("value"))
        if long:
            return (bid if 0 < bid < 1 else 0.0), (ask if 0 < ask < 1 else None)
        return (round(1 - ask, 4) if 0 < ask < 1 else 0.0), (round(1 - bid, 4) if 0 < bid < 1 else None)

    # ---- what a taker pays on a side: (implied price, dollars that can be staked there), (None, 0) = nothing on offer,
    #      None = this side wasn't read (keep the feed's)
    def take(self, venue, pe, pe_opp, eid=None):
        if venue == "kalshi":
            kt = pe.get("kt")
            m = self.k.get(kt.rsplit(":", 1)[0]) if kt else None
            if not m or m.get("status") not in (None, "active", "open"):
                return None
            yes = kt.endswith(":yes")
            p = _f(m.get("yes_ask_dollars" if yes else "no_ask_dollars"))
            n = _f(m.get("yes_ask_size_fp" if yes else "yes_bid_size_fp"))
            return (p, n * p) if 0 < p < 1 and n > 0 else (None, 0)
        if venue == "novig":
            nid, opp = pe.get("nid"), pe_opp.get("nid")
            if not nid or not opp or nid not in self.n_seen:
                return None
            b = self.n.get(opp)
            if not b or not 0 < b[0] < 1 or b[1] <= 0:
                return (None, 0)
            return (round(1 - b[0], 4), b[1] * (1 - b[0]))
        if venue == "prophetx":
            lid = pe.get("lid")
            if not lid or eid not in self.px_ev:
                return None
            lv = (self.px.get(lid) or {}).get("lv") or []
            return (lv[0][0], lv[0][1] * lv[0][0]) if lv and 0 < lv[0][0] < 1 else (None, 0)
        if venue == "polymarket_us":
            pm = pe.get("pm")
            m = self.pmk.get(pm.rsplit(":", 1)[0]) if pm else None
            if not m:
                return None
            px = self._pm_px(m, pm.endswith(":long"))
            return (px[1], None) if px and px[1] else (None, 0)        # size isn't in this read: None = keep what we had
        return None

    # ---- the maker's view of a side: (best resting bid, the ask we must stay under, $1 contracts at that bid), or None
    def make(self, venue, c):
        if venue == "kalshi":
            m = self.k.get(c["ticker"])
            if not m:
                return None
            yes = c["yn"] == "yes"
            bid = _f(m.get("yes_bid_dollars" if yes else "no_bid_dollars"))
            ask = _f(m.get("yes_ask_dollars" if yes else "no_ask_dollars"), 1.0) or 1.0
            return bid, ask, _f(m.get("yes_bid_size_fp" if yes else "yes_ask_size_fp"))
        if venue == "novig":
            if c["oid"] not in self.n_seen:
                return None
            own, opp = self.n.get(c["oid"]), self.n.get(c["opp"])
            return (own[0] if own else 0.0), (1 - opp[0] if opp else 1.0), (own[1] if own else 0.0)
        if venue == "prophetx":
            if c["eid"] not in self.px_ev:
                return None
            own, opp = self.px.get(c["sid"]), self.px.get(c["opp"])
            best = (round(1 - opp["lv"][0][0], 4), opp["lv"][0][1]) if opp and opp["lv"] else (0.0, 0.0)
            return best[0], (own["lv"][0][0] if own and own["lv"] else 1.0), best[1]
        if venue == "polymarket_us":
            px = self._pm_px(self.pmk.get(c["slug"]), c["long"])
            return None if px is None else (px[0], px[1] or 1.0, 0.0)
        return None


def _rows(game_docs, prop_docs):
    for d in game_docs:
        for l in d.get("lines") or []:
            yield d, l
    for d in prop_docs:
        for r in d.get("rows") or []:
            yield d, r


def load(game_docs, prop_docs, now, log=print, live=False):
    """read every linked venue market on the board once"""
    bk = Books()
    tickers, nev, pev = [], [], []
    for d in list(game_docs) + list(prop_docs):
        lk = d.get("links") or {}
        if len(_tail(lk.get("novig"))) > 20:
            nev.append(_tail(lk["novig"]))
        pt = _tail(lk.get("prophetx")).split("-")[-1]
        if pt.isdigit():
            pev.append(int(pt))
    kts, now_s = [], now.strftime("%Y-%m-%dT%H:%M:%SZ")
    for d, r in _rows(game_docs, prop_docs):
        if (d.get("commence") or "9") <= now_s and not live:          # a started game is never overlaid pre-game: don't spend the budget on it
            continue
        for q in r.get("quotes") or []:
            if q.get("book") == "kalshi":
                for pe in (q.get("prices") or {}).values():
                    if pe.get("kt"):
                        kts.append((d.get("commence") or "9", pe["kt"].rsplit(":", 1)[0]))
    # soonest games first: read alphabetically inside a 20 s budget, NBA filled it and NHL / NFL props were never read (Dec 22)
    tickers = [t for _, t in sorted(kts, key=lambda x: x[0])]
    pms = {}
    for d, r in _rows(game_docs, prop_docs):
        if any(q.get("book") == "polymarket_us" for q in r.get("quotes") or []):
            sl = _tail((d.get("links") or {}).get("polymarket_us"))
            if sl:
                pms[sl] = min(pms.get(sl) or "9", d.get("commence") or "9")
    pm_slugs = sorted(pms, key=pms.get)
    for name, fn in (("kalshi", lambda: bk.load_kalshi(tickers)), ("novig", lambda: bk.load_novig(now, nev, window=not live)), ("prophetx", lambda: bk.load_prophetx(pev)),
                     ("polymarket_us", lambda: bk.load_polymarket_events(pm_slugs) if POLY_DIRECT else None)):
        try:
            fn()
        except Exception as e:
            log(f"direct {name} failed: {type(e).__name__}: {str(e)[:120]}")
    if novig.have_key() and not bk.ok["novig"]:      # said out loud: one run in seven lost Novig for the whole run in silence (Dec 22)
        log(f"direct novig: no read this run ({novig.why()}, {bk.calls['novig']} calls)")
    return bk


def overlay(game_docs, prop_docs, bk, now, log=print, live=False):
    """lay each venue's own price and size over the feed's; returns per-venue counts. live=True: the docs are games in play built
    from the feed's live quotes (the live run), so the venue's live book belongs on them; pre-game docs of started games never"""
    iso = now.isoformat()
    st = {v: {"sides": 0, "gone": 0, "moved": 0, "diffs": []} for v in VENUES}
    start = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    for d, r in _rows(game_docs, prop_docs):
        if (d.get("commence") or "9") <= start and not live:
            continue        # in play: the venue's book is live now; against the pre-game fair its price read as a huge edge (Dec 17)
        outs = r.get("outcomes") or []
        touched = False
        if bk.ok.get("polymarket_us"):
            bk.pm_stamp(d, r)
        for q in r.get("quotes") or []:
            v = q.get("book")
            if v not in VENUES or not bk.ok[v] or len(outs) != 2:
                continue
            eid = None
            if v == "prophetx":
                t = _tail((d.get("links") or {}).get("prophetx")).split("-")[-1]
                eid = int(t) if t.isdigit() else None
            pr, hit = q.get("prices") or {}, False
            new = {}
            for o in outs:
                pe = pr.get(o)
                if not pe:
                    continue
                t = bk.take(v, pe, pr.get(outs[1 - outs.index(o)]) or {}, eid)
                if t is None:
                    new[o] = pe
                    continue
                hit = True
                price, dollars = t
                if price is None:
                    st[v]["gone"] += 1
                    continue
                fp = (r.get("fair") or {}).get(o)
                ne = build._price_entry(1 / price, C.book(v).get("fee"), fp)
                if v == "polymarket_us" and pe.get("cost") is not None and abs(ne["cost"] - pe["cost"]) > PM_OFF:
                    st[v]["off"] = st[v].get("off", 0) + 1          # most likely the wrong market: keep the feed's price, drop the id
                    pe.pop("pm", None)
                    new[o] = pe
                    continue
                for k in ("kt", "nid", "lid", "pm"):
                    if pe.get(k):
                        ne[k] = pe[k]
                ne["src"] = "direct"
                if dollars is not None:
                    ne["avail"] = int(dollars)
                elif pe.get("avail") is not None:
                    ne["avail"] = pe["avail"]
                if pe.get("cost") is not None:
                    st[v]["diffs"].append(abs(ne["cost"] - pe["cost"]))
                    if abs(ne["cost"] - pe["cost"]) >= 0.01:
                        st[v]["moved"] += 1
                        ne["feedCost"] = pe["cost"]
                st[v]["sides"] += 1
                new[o] = ne
            if hit:
                q["prices"], q["updated"], q["stale"], q["direct"] = new, iso, False, True
                touched = True
        if touched:
            best, best_venue = {}, {}
            for q in r["quotes"]:
                if q.get("stale"):
                    continue
                for o, pe in (q.get("prices") or {}).items():
                    for bucket, ok in ((best, True), (best_venue, q.get("venue"))):
                        if ok and pe.get("cost") is not None and (o not in bucket or pe["cost"] < bucket[o]["cost"]):
                            bucket[o] = {"book": q["book"], "name": q["name"], "am": pe.get("allInAm", pe.get("am")),
                                         "cost": pe["cost"], "edge": pe.get("edge"), "avail": pe.get("avail")}
            r["best"], r["bestVenue"] = best, best_venue
    out = {}
    for v, s in st.items():
        ds = sorted(s.pop("diffs"))
        out[v] = {**s, "medianDiff": round(ds[len(ds) // 2], 4) if ds else None, "calls": bk.calls[v], "secs": bk.secs[v]}
        if bk.ok[v]:
            log(f"direct {v}: {s['sides']} sides priced from its own book ({bk.calls[v]} calls, {bk.secs[v]} s), "
                f"{s['moved']} off the feed by 1c+, {s['gone']} no longer offered, median gap {out[v]['medianDiff']}"
                + (f", {s['off']} kept on the feed (12+ pts apart: a wrong match)" if s.get("off") else ""))
    return out
