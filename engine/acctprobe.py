"""Account probes (Dec 17): what Kalshi and Polymarket US return about Vince's own account. Read-only.

Keys (GitHub secrets, all optional): KALSHI_KEY_ID + KALSHI_PRIVATE_KEY (a read-scope key, PEM), POLYMARKET_KEY_ID +
POLYMARKET_SECRET_KEY (base64 Ed25519). This module signs GET requests only: nothing here places, changes or cancels an
order or moves money. Shapes and a few sample rows go to the private data repo latest/exch/acct_probe.json; the log
prints counts only (this repo's Actions logs are public).

Kalshi (docs.kalshi.com/getting_started/api_keys): KALSHI-ACCESS-KEY, KALSHI-ACCESS-TIMESTAMP (ms), KALSHI-ACCESS-SIGNATURE =
base64 signature of timestamp + METHOD + path (from the root, no query); RSA-PSS SHA-256 with digest-length salt, or
Ed25519 on the string itself.
Polymarket US (docs.polymarket.us/api/authentication): https://api.polymarket.us, X-PM-Access-Key, X-PM-Timestamp (ms),
X-PM-Signature = base64 Ed25519 signature of timestamp + METHOD + path; the secret's first 32 bytes are the seed.
"""
import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

KALSHI_HOSTS = ("https://api.elections.kalshi.com", "https://external-api.kalshi.com")
KALSHI_ROOT = "/trade-api/v2"
POLY_HOST = "https://api.polymarket.us"
UA = {"User-Agent": "slate-ledger (read-only account probe)", "Accept": "application/json", "Content-Type": "application/json"}


def _pem(s):
    s = (s or "").strip().replace("\\n", "\n")
    return s.encode()


def kalshi_sign(pem, msg):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ed25519, padding
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    key = load_pem_private_key(_pem(pem), password=None)
    if isinstance(key, ed25519.Ed25519PrivateKey):
        return base64.b64encode(key.sign(msg.encode())).decode()
    sig = key.sign(msg.encode(), padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH), hashes.SHA256())
    return base64.b64encode(sig).decode()


def kalshi_headers(key_id, pem, path, ts=None):
    ts = str(ts or int(time.time() * 1000))
    return {**UA, "KALSHI-ACCESS-KEY": key_id, "KALSHI-ACCESS-TIMESTAMP": ts,
            "KALSHI-ACCESS-SIGNATURE": kalshi_sign(pem, ts + "GET" + KALSHI_ROOT + path.split("?")[0])}


def poly_sign(secret_b64, msg):
    from cryptography.hazmat.primitives.asymmetric import ed25519
    raw = base64.b64decode((secret_b64 or "").strip() + "=" * (-len((secret_b64 or "").strip()) % 4))
    return base64.b64encode(ed25519.Ed25519PrivateKey.from_private_bytes(raw[:32]).sign(msg.encode())).decode()


def poly_headers(key_id, secret, path, ts=None):
    ts = str(ts or int(time.time() * 1000))
    return {**UA, "X-PM-Access-Key": key_id, "X-PM-Timestamp": ts, "X-PM-Signature": poly_sign(secret, ts + "GET" + path.split("?")[0])}


def _fetch(url, headers, timeout=10):
    """a GET; (status, parsed body | error text)"""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers, method="GET"), timeout=timeout) as r:
            return r.status, json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:240].decode("utf-8", "replace")
    except Exception as e:
        return type(e).__name__, str(e)[:160]


def _clip(x, n=3, depth=0):
    if depth > 6:
        return "..."
    if isinstance(x, dict):
        return {k: _clip(v, n, depth + 1) for k, v in list(x.items())[:60]}
    if isinstance(x, list):
        return [_clip(v, n, depth + 1) for v in x[:n]] + ([f"... {len(x) - n} more"] if len(x) > n else [])
    if isinstance(x, str) and len(x) > 200:
        return x[:200] + "..."
    return x


def _rows(body):
    """the length of the first list in a response (its rows), else None"""
    if isinstance(body, list):
        return len(body)
    if isinstance(body, dict):
        for v in body.values():
            if isinstance(v, list):
                return len(v)
    return None


def _shape(status, body):
    ok = status == 200
    return {"status": status, "rows": _rows(body) if ok else None, "keys": sorted(body.keys())[:40] if ok and isinstance(body, dict) else None,
            "sample": _clip(body) if ok else None, "error": None if ok else str(body)[:240]}


def kalshi_probe():
    kid, pem = os.environ.get("KALSHI_KEY_ID"), os.environ.get("KALSHI_PRIVATE_KEY")
    if not (kid and pem):
        return {"key": False}
    out = {"key": True, "routes": {}}
    host = None
    for h in KALSHI_HOSTS:           # the first host that takes the signature
        try:
            st, body = _fetch(h + KALSHI_ROOT + "/portfolio/balance", kalshi_headers(kid.strip(), pem, "/portfolio/balance"))
        except Exception as e:       # a key that won't load
            return {"key": True, "keyError": f"{type(e).__name__}: {str(e)[:120]}"}
        out["routes"].setdefault("/portfolio/balance", _shape(st, body))
        out.setdefault("hosts", {})[h] = st
        if st == 200:
            host, out["routes"]["/portfolio/balance"] = h, _shape(st, body)
            break
    if not host:
        return out
    out["host"] = host
    for path, q in (("/portfolio/fills", {"limit": 50}), ("/portfolio/positions", {"limit": 50}), ("/portfolio/settlements", {"limit": 50}),
                    ("/portfolio/orders", {"limit": 20}), ("/api_keys", None)):
        time.sleep(0.3)
        st, body = _fetch(host + KALSHI_ROOT + path + ("?" + urllib.parse.urlencode(q) if q else ""), kalshi_headers(kid.strip(), pem, path))
        out["routes"][path] = _shape(st, body)
    return out


def poly_probe():
    kid, sec = os.environ.get("POLYMARKET_KEY_ID"), os.environ.get("POLYMARKET_SECRET_KEY")
    if not (kid and sec):
        return {"key": False}
    out = {"key": True, "routes": {}}
    for path, q in (("/v1/account/balances", None), ("/v1/portfolio/positions", None), ("/v1/portfolio/activities", {"limit": 50}),
                    ("/v1/orders/open", None)):
        try:
            hdr = poly_headers(kid.strip(), sec, path)
        except Exception as e:
            return {"key": True, "keyError": f"{type(e).__name__}: {str(e)[:120]}"}
        st, body = _fetch(POLY_HOST + path + ("?" + urllib.parse.urlencode(q) if q else ""), hdr)
        out["routes"][path] = _shape(st, body)
        time.sleep(0.5)
    return out


def poly_market_probe(data_dir, log=print):
    """Polymarket US market data, for the fast loop and the shadow orders (Dec 17): how fast the gateway takes calls from
    here, what one event call carries (every market's best bid / ask?), the many-markets call, the BBO call, and whether
    the keyed host serves the same routes. GETs only. -> latest/exch/poly_probe.json"""
    import novig
    import polydepth
    GWH = polydepth.GW
    kid, sec = os.environ.get("POLYMARKET_KEY_ID"), os.environ.get("POLYMARKET_SECRET_KEY")
    slugs = []
    for e in novig._upcoming(data_dir, n=400):
        sl = polydepth.slug_from_payload(e)
        if sl and sl not in slugs:
            slugs.append(sl)
    res = {"at": time.time(), "eventSlugs": len(slugs)}
    burst, first = [], None
    t0 = time.time()
    for sl in slugs[:20]:                       # 20 event calls a quarter second apart: does the gateway throttle this address?
        st, body = _fetch(f"{GWH}/v1/events/slug/{sl}", polydepth.UA, timeout=15)
        burst.append(st)
        if st == 200 and first is None:
            first = body
        time.sleep(0.25)
    res["burst"] = {"calls": len(burst), "secs": round(time.time() - t0, 1), "statuses": {str(k): burst.count(k) for k in set(burst)}}
    evs = (first or {}).get("events") or ([first["event"]] if (first or {}).get("event") else [])
    mks = (evs[0].get("markets") or []) if evs else []
    res["event"] = {"keys": sorted(evs[0].keys())[:60] if evs else None, "markets": len(mks),
                    "withBid": sum(1 for m in mks if (m.get("bestBidQuote") or {}).get("value") not in (None, "", "0")),
                    "withAsk": sum(1 for m in mks if (m.get("bestAskQuote") or {}).get("value") not in (None, "", "0")),
                    "types": sorted({str(m.get("sportsMarketType")) for m in mks})[:40],
                    "sample": [_clip({k: m.get(k) for k in ("slug", "question", "sportsMarketType", "line", "bestBidQuote", "bestAskQuote", "feeCoefficient",
                                                             "orderPriceMinTickSize", "minimumTradeQty", "volume", "volume24hr", "status", "active", "closed", "marketSides")}, 4)
                               for m in sorted(mks, key=lambda m: -float(m.get("volume") or 0))[:3]]}
    ms = [m.get("slug") for m in sorted(mks, key=lambda m: -float(m.get("volume") or 0)) if m.get("slug")]
    if ms:
        time.sleep(1)
        q = "&".join("slug=" + urllib.parse.quote(x) for x in ms[:40])
        st, body = _fetch(f"{GWH}/v1/markets?{q}&limit=100", polydepth.UA, timeout=15)
        got = (body.get("markets") if isinstance(body, dict) else body) if st == 200 else None
        res["many"] = {"asked": min(40, len(ms)), "status": st, "returned": len(got) if isinstance(got, list) else None,
                       "withBid": sum(1 for m in got or [] if isinstance(m, dict) and (m.get("bestBidQuote") or {}).get("value") not in (None, "", "0")),
                       "topKeys": sorted(body.keys())[:20] if isinstance(body, dict) else None, "error": None if st == 200 else str(body)[:200]}
        time.sleep(1)
        st, body = _fetch(f"{GWH}/v1/markets/{ms[0]}/bbo", polydepth.UA, timeout=15)
        res["bbo"] = _shape(st, body)
        if kid and sec:                          # the keyed host: the same reads with the signature
            for path in (f"/v1/markets/{ms[0]}/bbo", f"/v1/markets/{ms[0]}/book", f"/v1/events/slug/{slugs[0]}", "/v1/markets"):
                try:
                    st, body = _fetch(POLY_HOST + path + ("?limit=2" if path == "/v1/markets" else ""), poly_headers(kid.strip(), sec, path), timeout=15)
                except Exception as e:
                    st, body = type(e).__name__, str(e)[:120]
                res.setdefault("keyed", {})[path.replace(ms[0], "<market>").replace(slugs[0], "<event>")] = {"status": st, "keys": sorted(body.keys())[:12] if isinstance(body, dict) else None,
                                                                                                           "error": None if st == 200 else str(body)[:160]}
                time.sleep(0.5)
    os.makedirs(os.path.join(data_dir, "latest", "exch"), exist_ok=True)
    json.dump(res, open(os.path.join(data_dir, "latest", "exch", "poly_probe.json"), "w"), indent=1)
    log(f"poly market probe: {res['eventSlugs']} event slugs, burst {res['burst']['statuses']} in {res['burst']['secs']} s, one event {res['event']['markets']} markets "
        f"({res['event']['withBid']} with a bid, {res['event']['withAsk']} with an ask), many-markets {res.get('many', {}).get('returned')} of {res.get('many', {}).get('asked')}, "
        f"bbo {res.get('bbo', {}).get('status')}, keyed {({k: v['status'] for k, v in (res.get('keyed') or {}).items()})}")
    return res


def novig_probe():
    """Novig's account routes (docs.novig.com: management::read): the cash wallet and its transactions. GETs only."""
    import novig
    if not novig.have_key():
        return {"key": False}
    out = {"key": True, "routes": {}}
    for path, q in (("/v3/account/balance", None), ("/v3/account/transactions", {"limit": 50}), ("/v3/account/transfers", {"limit": 20}),
                    ("/v3/subaccounts", None), ("/v3/keys", None),
                    # his own bets, for auto-logging (Dec 27; docs.novig.com lists them; whether a management key may read them is the question)
                    ("/v3/orders", {"limit": 20}), ("/v3/portfolio/fills", {"limit": 50}), ("/v3/portfolio/positions", {"limit": 50}),
                    ("/v3/history/positions", {"limit": 50}), ("/v3/portfolio/pnl", None)):
        try:
            d = novig._get(path, q, 8)
        except Exception as e:
            return {"key": True, "keyError": f"{type(e).__name__}: {str(e)[:120]}"}
        err = isinstance(d, dict) and d.get("_error")
        out["routes"][path] = _shape(err or 200, d.get("_body") if err else d)
        if path == "/v3/account/transactions" and not err:      # which kinds of rows exist (deposit, withdrawal, fill, ...)
            kinds = {}
            for r in (d.get("items") or []):
                kinds[r.get("kind")] = kinds.get(r.get("kind"), 0) + 1
            out["kinds"] = kinds
        time.sleep(0.4)
    return out


def prophetx_probe():
    """ProphetX's balance route with the trading token (login, then GETs only); candidates until one answers"""
    import prophetx
    if prophetx.mode() != "trading":
        return {"key": False}
    hdr, mm, _ = prophetx._auth()
    if not hdr:
        return {"key": True, "keyError": "login failed"}
    out = {"key": True, "routes": {}}
    for path in (mm + "/get_balance", "/v2" + mm + "/get_balance", mm + "/get_wallet_balance", mm + "/get_wager_histories", "/v2" + mm + "/get_wager_histories",
                 mm + "/get_my_wagers"):
        d = prophetx._req(path, {"limit": 20} if "wager" in path else None, headers=hdr)
        err = isinstance(d, dict) and d.get("_error")
        out["routes"][path] = _shape(err or 200, d.get("_body") if err else d)
    # his own bets, for auto-logging (Dec 27): the v2 history route answered "missing date range param"; which names it wants is
    # not in what we have, so try the likely ones (the last 3 days, unix seconds) until one answers 200
    now = int(time.time())
    path = "/v2" + mm + "/get_wager_histories"
    for a, b in (("from", "to"), ("start_time", "end_time"), ("from_time", "to_time"), ("start_date", "end_date"), ("from_date", "to_date"),
                 ("updated_at_from", "updated_at_to"), ("created_at_from", "created_at_to")):
        d = prophetx._req(path, {a: now - 3 * 86400, b: now, "limit": 50}, headers=hdr)
        err = isinstance(d, dict) and d.get("_error")
        out["routes"][f"{path}?{a}&{b}"] = _shape(err or 200, d.get("_body") if err else d)
        time.sleep(1.1)
        if not err:
            out["wagerParams"] = [a, b]
            break
    return out


def run(data_dir, log=print):
    res = {"at": time.time(), "kalshi": kalshi_probe(), "polymarket": poly_probe()}
    for v, fn in (("novig", novig_probe), ("prophetx", prophetx_probe)):
        try:
            res[v] = fn()
        except Exception as e:
            res[v] = {"key": True, "keyError": f"{type(e).__name__}: {str(e)[:120]}"}
    os.makedirs(os.path.join(data_dir, "latest", "exch"), exist_ok=True)
    json.dump(res, open(os.path.join(data_dir, "latest", "exch", "acct_probe.json"), "w"), indent=1)
    for v in ("kalshi", "polymarket", "novig", "prophetx"):
        r = res[v]
        if not r.get("key"):
            log(f"acct probe {v}: no key")
        elif r.get("keyError"):
            log(f"acct probe {v}: key did not load ({r['keyError'].split(':')[0]})")
        else:
            rt = r.get("routes") or {}
            log(f"acct probe {v}: " + ", ".join(f"{p.split('/')[-1]} {s['status']}" + (f" ({s['rows']} rows)" if s.get("rows") is not None else "") for p, s in rt.items()))
    return res
