"""One-off probes (Dec 17): is Polymarket US's trade tape public, what does ProphetX's many-events call return, and can
Kalshi give many markets' best prices in one call. Shapes only, to latest/exch/probe2.json in the private data repo."""
import json
import os
import time
import urllib.request

import kalshi
import novig
import polydepth
import prophetx


def _clip(x, n=3, depth=0):
    if isinstance(x, list):
        return [_clip(v, n, depth + 1) for v in x[:n]]
    if isinstance(x, dict):
        return {k: _clip(v, n, depth + 1) for k, v in list(x.items())[:45]}
    return x if not isinstance(x, str) else x[:160]


def _raw(url, timeout=10):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=polydepth.UA), timeout=timeout) as r:
            body = r.read()[:4000].decode("utf-8", "replace")
            try:
                return {"status": r.status, "json": _clip(json.loads(body), 4)}
            except Exception:
                return {"status": r.status, "text": body[:300]}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "text": e.read()[:200].decode("utf-8", "replace")}
    except Exception as e:
        return {"status": type(e).__name__, "text": str(e)[:160]}


def run(data_dir, log=print):
    res = {"at": time.time()}
    evs = novig._upcoming(data_dir, n=400)
    # Polymarket: an event slug from the feed, its markets, then candidate tape routes
    slug = next((s for s in (polydepth.slug_from_payload(e) for e in evs) if s), None)
    pm = {"slug": slug}
    if slug:
        ev = _raw(f"{polydepth.GW}/v1/events/slug/{slug}")
        time.sleep(2)
        full = None
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{polydepth.GW}/v1/events/slug/{slug}", headers=polydepth.UA), timeout=10) as r:
                full = json.loads(r.read().decode())
        except Exception as e:
            pm["eventErr"] = str(e)[:120]
        mk = None

        def walk(x):
            nonlocal mk
            if mk:
                return
            if isinstance(x, dict):
                if x.get("slug") and ("marketSides" in x or "sportsMarketType" in x):
                    mk = x
                    return
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(full)
        pm["marketKeys"] = sorted(mk.keys())[:60] if mk else None
        pm["marketSample"] = _clip({k: v for k, v in (mk or {}).items() if k not in ("description", "rules")}, 3)
        ms = (mk or {}).get("slug")
        mid = (mk or {}).get("id")
        pm["tries"] = {}
        for path in ([f"/v1/markets/{ms}/trades", f"/v1/markets/{ms}/trades?limit=5", f"/v1/markets/{ms}/fills", f"/v1/markets/{ms}/history",
                      f"/v1/markets/{ms}/prices-history", f"/v1/markets/{ms}/stats", f"/v1/markets/{ms}", f"/v1/trades?market={ms}&limit=5",
                      f"/v1/trades?marketSlug={ms}&limit=5", f"/v1/markets/{ms}/book"] if ms else []) + \
                    ([f"/v1/trades?marketId={mid}&limit=5", f"/v1/markets/{mid}/trades"] if mid else []):
            pm["tries"][path.replace(str(ms), "<slug>").replace(str(mid), "<id>") if ms else path] = _raw(polydepth.GW + path)
            time.sleep(2)
    res["polymarket"] = pm
    # ProphetX: the many-events call
    px = {"mode": prophetx.mode()}
    if px["mode"]:
        hdr, p1, p4 = prophetx._auth()
        ids = [i for i in (prophetx.feed_ids(e)[0] for e in evs) if i][:3]
        px["ids"] = len(ids)
        if hdr and ids:
            for name, params in (("comma", {"event_ids": ",".join(map(str, ids))}),):
                d = prophetx._req(p4 + "/get_multiple_markets", params, headers=hdr)
                px[name] = {"top": _clip(d, 2), "dataType": type((d or {}).get("data")).__name__ if isinstance(d, dict) else None,
                            "dataKeys": list((d.get("data") or {}).keys())[:6] if isinstance(d, dict) and isinstance(d.get("data"), dict) else None,
                            "strikes": len(prophetx.ladders(prophetx.all_markets(d)))}
            one = prophetx.markets(ids[0])
            px["oneEventStrikes"] = len(prophetx.ladders(one))
    res["prophetx"] = px
    # Kalshi: many tickers in one /markets call
    ks = []
    for e in evs:
        for bm in e.get("bookmakers") or []:
            if bm.get("key") == "kalshi":
                for m in bm.get("markets") or []:
                    for o in m.get("outcomes") or []:
                        lk = o.get("link") or ""
                        if "marketTicker=" in lk:
                            t = lk.split("marketTicker=")[1].split("&")[0]
                            if t not in ks:
                                ks.append(t)
        if len(ks) >= 150:
            break
    kz = {"tickers": len(ks)}
    for n in (5, 100):
        d = kalshi.get("/markets", {"tickers": ",".join(ks[:n]), "limit": 1000})
        got = d.get("markets") if isinstance(d, dict) else None
        kz[f"n{n}"] = {"returned": len(got) if got else 0, "error": d.get("_error") if isinstance(d, dict) else None,
                       "sample": {k: v for k, v in (got[0].items() if got else []) if any(w in k for w in ("bid", "ask", "ticker", "price", "liquid", "volume", "open_interest", "status", "size"))}}
    res["kalshi"] = kz
    os.makedirs(os.path.join(data_dir, "latest", "exch"), exist_ok=True)
    json.dump(res, open(os.path.join(data_dir, "latest", "exch", "probe2.json"), "w"), indent=1)
    log(f"probe2: polymarket {len(pm.get('tries') or {})} routes tried, prophetx multi {px.get('comma', {}).get('strikes')} strikes "
        f"(one event {px.get('oneEventStrikes')}), kalshi {kz.get('n100', {}).get('returned')} of 100 markets in one call")
    return res
