"""One-off probe: how to read Polymarket US order-book depth for a quote the Odds API gives us (mode polyprobe).

The Odds API rarely carries Polymarket US bet limits (70 of 1,319 outcomes on one NFL game, Dec 14), so the size behind
a Polymarket price has to come from Polymarket's own public gateway (gateway.polymarket.us: /v1/market/id/{id},
/v1/market/slug/{slug}, /v1/markets/{slug}/book). This finds how an Odds API quote (with includeSids / includeLinks)
maps onto a gateway market and its book, and saves what it saw to the private data repo (probe/poly/). Logs print
status codes, counts and key names only.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

DATA_DIR = os.environ.get("DATA_DIR", "data")
OUT = os.path.join(DATA_DIR, "probe", "poly")
os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (slate-ledger research)", "Accept": "application/json"}
GW = "https://gateway.polymarket.us"
_last = [0.0]


def get(url, params=None, gap=2.0):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    if "polymarket" in url:          # Cloudflare in front of the gateway: one call every 2 s
        w = _last[0] + gap - time.time()
        if w > 0:
            time.sleep(w)
        _last[0] = time.time()
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.status, json.loads(r.read().decode() or "null")
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:
                time.sleep(int(e.headers.get("Retry-After") or 10) + 1)
                continue
            return e.code, None
        except Exception as e:
            return type(e).__name__, None
    return "gave up", None


def keys_of(x, depth=0):
    if isinstance(x, dict):
        return {k: keys_of(v, depth + 1) if depth < 3 else "…" for k, v in list(x.items())[:30]}
    if isinstance(x, list):
        return [keys_of(x[0], depth + 1)] if x else []
    return type(x).__name__


report, saved = {}, {}
key = os.environ.get("ODDS_API_KEY")
base = "https://api.the-odds-api.com/v4"
now = datetime.now(timezone.utc)
for sport, mk in (("basketball_nba", "h2h,spreads,totals,player_points"), ("americanfootball_nfl", "h2h,spreads,totals,player_receptions")):
    st, evs = get(f"{base}/sports/{sport}/events", {"apiKey": key, "commenceTimeFrom": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                     "commenceTimeTo": (now + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")})
    if not evs:
        report[sport] = {"events": st}
        print(f"polyprobe {sport}: events {st}")
        continue
    ev = evs[0]
    st, odds = get(f"{base}/sports/{sport}/events/{ev['id']}/odds", {"apiKey": key, "bookmakers": "polymarket_us,kalshi",
                   "markets": mk, "oddsFormat": "decimal", "includeSids": "true", "includeLinks": "true", "includeBetLimits": "true"})
    pm = [b for b in (odds or {}).get("bookmakers", []) if b["key"] == "polymarket_us"]
    rep = {"odds": st, "event": f"{ev['away_team']} @ {ev['home_team']}", "hasPoly": bool(pm)}
    saved[sport + "_odds"] = pm
    print(f"polyprobe {sport}: odds {st}, polymarket_us {'yes' if pm else 'no'}")
    if not pm:
        report[sport] = rep
        continue
    b = pm[0]
    rep["bookmaker"] = {"link": b.get("link"), "sid": b.get("sid")}
    tries = []
    for m in b["markets"][:4]:
        rep.setdefault("markets", []).append({"key": m["key"], "link": m.get("link"), "sid": m.get("sid"),
                                              "outcomes": [{k: o.get(k) for k in ("name", "point", "description", "price", "sid", "link", "bet_limit")}
                                                           for o in m["outcomes"][:4]]})
        for o in m["outcomes"][:2]:
            for label, url in (("market/id <outcome sid>", f"{GW}/v1/market/id/{o.get('sid')}"),
                               ("market/id <market sid>", f"{GW}/v1/market/id/{m.get('sid')}") if m.get("sid") else (None, None)):
                if not label or not o.get("sid"):
                    continue
                st, body = get(url)
                tries.append({"try": label, "status": st, "shape": keys_of(body) if body else None})
                saved[f"{sport}_{m['key']}_{label.split()[-1]}_{o.get('sid')}"] = body
                print(f"polyprobe {sport} {m['key']} {label}: {st}")
    slug = (b.get("link") or "").rstrip("/").split("/")[-1]
    if slug:
        for label, url in (("events/slug", f"{GW}/v1/events/slug/{slug}"), ("event/slug", f"{GW}/v1/event/slug/{slug}"),
                           ("events?slug", f"{GW}/v1/events?slug={slug}"), ("markets?eventSlug", f"{GW}/v1/markets?eventSlug={slug}&limit=50"),
                           ("search", f"{GW}/v1/search?query={urllib.parse.quote(slug)}")):
            st, body = get(url)
            tries.append({"try": label, "status": st, "shape": keys_of(body) if body else None})
            saved[f"{sport}_{label.replace('/', '_').replace('?', '_')}"] = body
            print(f"polyprobe {sport} {label}: {st}")
    # a book for any market slug we found
    slugs = []
    for k, v in list(saved.items()):
        if not k.startswith(sport) or not isinstance(v, dict):
            continue
        for mkt in ([v.get("market")] if v.get("market") else []) + (v.get("markets") or []) + \
                   [mm for e in (v.get("events") or ([v.get("event")] if v.get("event") else [])) for mm in (e.get("markets") or [])]:
            if isinstance(mkt, dict) and mkt.get("slug"):
                slugs.append(mkt["slug"])
    for s in list(dict.fromkeys(slugs))[:3]:
        st, body = get(f"{GW}/v1/markets/{s}/book")
        tries.append({"try": "book", "slug": s, "status": st, "shape": keys_of(body) if body else None})
        saved[f"{sport}_book_{s}"] = body
        print(f"polyprobe {sport} book: {st}")
    rep["tries"] = tries
    report[sport] = rep

json.dump(report, open(os.path.join(OUT, "report.json"), "w"), indent=1)
json.dump(saved, open(os.path.join(OUT, "raw.json"), "w"), indent=1)
print(f"polyprobe: saved {len(saved)} payloads")
