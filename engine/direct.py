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
import prophetx

VENUES = ("kalshi", "novig", "prophetx")
NOVIG_QTY = 0.01            # Novig qty -> $1 contracts (checked against the feed's dollars on offer, Dec 17)


def _f(x, d=0.0):
    try:
        return float(x)
    except Exception:
        return d


def _tail(link):
    return (link or "").split("?")[0].rstrip("/").split("/")[-1]


class Books:
    def __init__(self):
        self.k, self.n, self.nmid, self.nvol, self.px, self.px_ev = {}, {}, {}, {}, {}, set()
        self.n_seen = set()
        self.ok = {v: False for v in VENUES}
        self.calls = {v: 0 for v in VENUES}
        self.secs = {v: 0.0 for v in VENUES}

    # ---- loading
    def load_kalshi(self, tickers, budget=20):
        t0, tickers = time.time(), sorted(set(tickers))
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

    def load_novig(self, now, event_ids, hours=50, budget=25):
        if not novig.have_key():
            return
        t0, after, pages = time.time(), None, 0
        lo, hi = int((now - timedelta(hours=1)).timestamp() * 1000), int((now + timedelta(hours=hours)).timestamp() * 1000)
        while pages < 8 and time.time() - t0 < budget:          # everything starting in the window, 5,000 markets a page
            d = novig.get("/v3/catalog/markets", {"startsAfter": lo, "startsBefore": hi, "limit": 5000, "after": after}, timeout=20)
            self.calls["novig"] += 1
            pages += 1
            if not isinstance(d, dict) or d.get("_error"):
                break
            self._novig_items(d.get("items"))
            after = d.get("next")
            if not after or not d.get("items"):
                break
        if len(self.n_seen) < 100:          # the window read gave nothing useful: game by game instead
            for eid in list(dict.fromkeys(event_ids))[:90]:
                if time.time() - t0 > budget:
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
        return None


def _rows(game_docs, prop_docs):
    for d in game_docs:
        for l in d.get("lines") or []:
            yield d, l
    for d in prop_docs:
        for r in d.get("rows") or []:
            yield d, r


def load(game_docs, prop_docs, now, log=print):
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
    for d, r in _rows(game_docs, prop_docs):
        for q in r.get("quotes") or []:
            if q.get("book") == "kalshi":
                for pe in (q.get("prices") or {}).values():
                    if pe.get("kt"):
                        tickers.append(pe["kt"].rsplit(":", 1)[0])
    for name, fn in (("kalshi", lambda: bk.load_kalshi(tickers)), ("novig", lambda: bk.load_novig(now, nev)), ("prophetx", lambda: bk.load_prophetx(pev))):
        try:
            fn()
        except Exception as e:
            log(f"direct {name} failed: {type(e).__name__}: {str(e)[:120]}")
    return bk


def overlay(game_docs, prop_docs, bk, now, log=print):
    """lay each venue's own price and size over the feed's; returns per-venue counts"""
    iso = now.isoformat()
    st = {v: {"sides": 0, "gone": 0, "moved": 0, "diffs": []} for v in VENUES}
    for d, r in _rows(game_docs, prop_docs):
        outs = r.get("outcomes") or []
        touched = False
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
                for k in ("kt", "nid", "lid"):
                    if pe.get(k):
                        ne[k] = pe[k]
                ne["avail"], ne["src"] = int(dollars), "direct"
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
                f"{s['moved']} off the feed by 1c+, {s['gone']} no longer offered, median gap {out[v]['medianDiff']}")
    return out
