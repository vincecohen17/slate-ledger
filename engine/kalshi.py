"""Kalshi's own public market data (Dec 16): real order books and the trade tape, no key, no Odds API credits.

Read-only. Nothing here places, changes or cancels an order (CLAUDE.md rule); the shadow order manager (shadow.py) only
decides what it would do and checks the tape for what would have filled.

REST, https://api.elections.kalshi.com/trade-api/v2: /events (with_nested_markets), /markets, /markets/{ticker}/orderbook
(resting bids only, per side, ascending: the best bid is the last pair; the ask on yes = 1 - best no bid),
/markets/trades (ticker, min_ts; yes_price, no_price, count, taker_side, created_time). Prices in cents.
"""
import json
import time
import urllib.parse
import urllib.request

BASE = "https://api.elections.kalshi.com/trade-api/v2"
UA = {"User-Agent": "slate-ledger (read-only market data)", "Accept": "application/json"}
GAP = 0.12                 # seconds between calls: well under the public read budget
_last = [0.0]


def get(path, params=None, timeout=15, tries=3):
    url = BASE + path + ("?" + urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None}) if params else "")
    for i in range(tries):
        wait = GAP - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429 and i < tries - 1:
                time.sleep(1.5 * (i + 1))
                continue
            return {"_error": e.code, "_body": e.read()[:300].decode("utf-8", "replace")}
        except Exception as e:
            if i == tries - 1:
                return {"_error": type(e).__name__, "_body": str(e)[:200]}
    return {"_error": "tries"}


def paged(path, key, params=None, pages=10):
    out, cur = [], None
    for _ in range(pages):
        d = get(path, {**(params or {}), "cursor": cur})
        if d.get("_error"):
            out.append({"_error": d["_error"], "_body": d.get("_body")})
            break
        out.extend(d.get(key) or [])
        cur = d.get("cursor")
        if not cur:
            break
    return out


SAMPLE = {}       # one raw trade and the count read this run (shadow.py saves it: the tape's field names are checked there)


def _levels(rows):
    out = []
    for r in rows or []:
        try:
            p, q = float(r[0]), float(r[1])
        except Exception:
            continue
        out.append((p / 100 if p > 1 else p, q))        # dollars ("0.1700") or cents (17)
    return sorted(out)


def book(ticker, depth=20):
    """{"yes": [(price, contracts)...], "no": [...]} resting bids, ascending (best bid last), or None"""
    d = get(f"/markets/{ticker}/orderbook", {"depth": depth})
    ob = d.get("orderbook_fp") or d.get("orderbook")
    if not isinstance(ob, dict):
        return None
    return {"yes": _levels(ob.get("yes_dollars") or ob.get("yes")), "no": _levels(ob.get("no_dollars") or ob.get("no"))}


def trades(ticker, min_ts, pages=3):
    """the tape since min_ts (seconds): [{t (seconds), yes (price of yes, dollars), n (contracts), taker ("yes" | "no")}]"""
    from datetime import datetime
    out = []
    for t in paged("/markets/trades", "trades", {"ticker": ticker, "min_ts": int(min_ts), "limit": 1000}, pages=pages):
        if not isinstance(t, dict) or "_error" in t:
            if isinstance(t, dict):
                SAMPLE["error"] = t
            continue
        SAMPLE.setdefault("raw", t)
        SAMPLE["seen"] = SAMPLE.get("seen", 0) + 1
        yp = t.get("yes_price_dollars")
        if yp is None and t.get("yes_price") is not None:
            yp = float(t["yes_price"]) / 100
        n = t.get("count_fp") if t.get("count_fp") is not None else t.get("count")
        try:
            ts = datetime.fromisoformat(str(t.get("created_time")).replace("Z", "+00:00")).timestamp()
            out.append({"t": ts, "yes": float(yp), "n": float(n), "taker": t.get("taker_side")})
            SAMPLE["parsed"] = SAMPLE.get("parsed", 0) + 1
        except Exception:
            continue
    return out


def probe(data_dir, log=print):
    """what the public API returns for sports: series, events with their markets, one order book, one tape"""
    import os
    res = {"at": time.time()}
    ser = paged("/series", "series", {"category": "Sports"}, pages=3)
    res["series"] = [{k: s.get(k) for k in ("ticker", "title", "category", "tags", "frequency")} for s in ser if isinstance(s, dict)][:600]
    ev = paged("/events", "events", {"status": "open", "limit": 200, "with_nested_markets": "true"}, pages=25)
    sports = [e for e in ev if isinstance(e, dict) and (e.get("category") == "Sports" or "_error" in e)]
    res["nEvents"], res["nSports"] = len(ev), len(sports)
    res["categories"] = sorted({str(e.get("category")) for e in ev if isinstance(e, dict)})
    by = {}
    for e in sports:
        by.setdefault(e.get("series_ticker"), []).append(e)
    res["seriesOpen"] = {k: len(v) for k, v in by.items()}
    keep = []
    for st, es in by.items():
        for e in es[:2]:            # two events a series, every field, up to 6 markets each
            ms = e.get("markets") or []
            keep.append({**{k: v for k, v in e.items() if k != "markets"}, "nMarkets": len(ms), "markets": ms[:6]})
    res["events"] = keep[:160]
    liquid = sorted((m for e in sports for m in e.get("markets") or [] if isinstance(m, dict)), key=lambda m: -(m.get("volume") or 0))[:2]
    res["books"] = [{"ticker": m.get("ticker"), "book": get(f"/markets/{m.get('ticker')}/orderbook", {"depth": 10}),
                     "trades": get("/markets/trades", {"ticker": m.get("ticker"), "limit": 8})} for m in liquid]
    links = {}
    import glob
    for fn in glob.glob(os.path.join(data_dir, "latest", "raw", "event_*.json"))[:400]:
        try:
            p = json.load(open(fn))
        except Exception:
            continue
        for bm in p.get("bookmakers") or []:
            if bm.get("key") in ("kalshi", "novig", "prophetx", "polymarket_us") and bm["key"] not in links:
                o = next((o for m in bm.get("markets") or [] for o in m.get("outcomes") or [] if o.get("link")), None)
                links[bm["key"]] = {"sport": p.get("sport_key"), "home": p.get("home_team"), "away": p.get("away_team"), "commence": p.get("commence_time"),
                                    "link": bm.get("link"), "outcomeLink": (o or {}).get("link"),
                                    "markets": sorted({m.get("key") for m in bm.get("markets") or []})[:40]}
    res["feedLinks"] = links
    os.makedirs(os.path.join(data_dir, "latest", "exch"), exist_ok=True)
    json.dump(res, open(os.path.join(data_dir, "latest", "exch", "kalshi_probe.json"), "w"), indent=1)
    log(f"kalshi probe: {len(res['series'])} sports series, {res['nSports']} open sports events of {res['nEvents']}, {len(by)} series with open events")
    return res
