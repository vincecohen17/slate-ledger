"""Novig's own API, read-only (Dec 16). Needs a management::read key in the secrets NOVIG_KEY_ID / NOVIG_PRIVATE_KEY.

Nothing here places, changes or cancels an order or moves money: a management::read key cannot, and this module only
signs GET requests. Signing (docs.novig.com/api/signing): headers Novig-Key-Id, Novig-Timestamp (ms), Novig-Signature
(base64) over six LF-joined lines: NOVIG-V3, timestamp, METHOD, path, canonical query, sha256 hex of the body.
Catalog: /v3/catalog/markets, /v3/catalog/markets/{id}/book (bids only an outcome; the ask = 1 - the other's bid),
/v3/catalog/markets/{id}/trades (the tape, newest first). Host https://api.novig.com.
"""
import base64
import hashlib
import json
import os
import time
import urllib.parse
import urllib.request

HOST = "https://api.novig.com"
SAFE = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"


def canon_query(q):
    if not q:
        return ""
    pairs = []
    for part in q.split("&"):
        k, _, v = part.partition("=")
        pairs.append((urllib.parse.unquote(k), urllib.parse.unquote(v)))
    enc = lambda s: urllib.parse.quote(s, safe=SAFE)
    return "&".join(f"{enc(k)}={enc(v)}" for k, v in sorted(pairs))


def canonical(ts, method, path, query="", body=b""):
    return "\n".join(["NOVIG-V3", str(ts), method.upper(), path, canon_query(query), hashlib.sha256(body).hexdigest()])


def sign(pem, msg):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    key = load_pem_private_key(pem.encode() if isinstance(pem, str) else pem, password=None)
    if isinstance(key, ed25519.Ed25519PrivateKey):
        return base64.b64encode(key.sign(msg.encode())).decode()
    return base64.b64encode(key.sign(msg.encode(), ec.ECDSA(hashes.SHA256()))).decode()      # P-256: DER


def have_key():
    return bool(os.environ.get("NOVIG_KEY_ID") and os.environ.get("NOVIG_PRIVATE_KEY"))


STATE = {"stop": False, "errors": 0}      # a 429, a 451 or three errors in a run stop every further read in that run
STOP_NOW = (429, 451)                     # 451 = Novig refuses where this machine is (some GitHub runners, Dec 22): no later read can work


def get(path, params=None, timeout=6):
    """a signed GET; returns the parsed body or {"_error": code, "_body": text}"""
    if STATE["stop"]:
        return {"_error": "stopped"}
    d = _get(path, params, timeout)
    if isinstance(d, dict) and d.get("_error"):
        STATE["errors"] += 1
        STATE["last"] = {"code": d["_error"], "path": path.split("/")[-1], "body": str(d.get("_body"))[:160]}
        if d["_error"] in STOP_NOW or STATE["errors"] >= 3:
            STATE["stop"] = True
    return d


def why():
    """the last failed read as "<status or error name> on <route's last part>": for logs, never the response body"""
    l = STATE.get("last") or {}
    return f"{l.get('code')} on {l.get('path')}" if l else "no error recorded"


def _get(path, params, timeout):
    q = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None})
    ts = int(time.time() * 1000)
    hdr = {"Accept": "application/json", "User-Agent": "slate-ledger (read-only)", "Novig-Key-Id": os.environ["NOVIG_KEY_ID"],
           "Novig-Timestamp": str(ts), "Novig-Signature": sign(os.environ["NOVIG_PRIVATE_KEY"], canonical(ts, "GET", path, q))}
    try:
        with urllib.request.urlopen(urllib.request.Request(HOST + path + ("?" + q if q else ""), headers=hdr), timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"_error": e.code, "_body": e.read()[:400].decode("utf-8", "replace")}
    except Exception as e:
        return {"_error": type(e).__name__, "_body": str(e)[:200]}


def _clip(x, n=3):
    """a small sample of a response: its shape, not the whole market list"""
    if isinstance(x, list):
        return [_clip(v, n) for v in x[:n]]
    if isinstance(x, dict):
        return {k: _clip(v, n) for k, v in list(x.items())[:40]}
    return x


def _upcoming(data_dir, n=40):
    """raw feed events that haven't started, soonest first (a checkout resets mtimes, so go by the start time)"""
    import glob
    from datetime import datetime, timedelta, timezone
    lo = (datetime.now(timezone.utc) + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    evs = []
    for fn in glob.glob(os.path.join(data_dir, "latest", "raw", "event_*.json")):
        try:
            ev = json.load(open(fn))
        except Exception:
            continue
        if isinstance(ev, dict) and str(ev.get("commence_time") or "") > lo:
            evs.append(ev)
    return sorted(evs, key=lambda e: e["commence_time"])[:n]


def feed_ids(ev):
    """from a raw feed event: (Novig event id from the bookmaker link, [(market key, outcome name, point, description, id in the outcome link)])"""
    bm = next((b for b in ev.get("bookmakers") or [] if b.get("key") == "novig"), None)
    if not bm:
        return None, []
    eid = (bm.get("link") or "").rstrip("/").split("/")[-1] or None
    outs = []
    for m in bm.get("markets") or []:
        for o in m.get("outcomes") or []:
            lk = o.get("link") or ""
            oid = lk.split("/events/")[1].split("/")[0] if "/events/" in lk else None
            outs.append((m.get("key"), o.get("name"), o.get("point"), o.get("description"), oid))
    return eid, outs


def _match_probe(data_dir):
    """do the feed's Novig ids match the catalog's? one board event: its catalog markets, where the feed ids land, a real book and tape"""
    tried = 0
    for ev in _upcoming(data_dir):
        eid, outs = feed_ids(ev)
        if not eid or not outs:
            continue
        mk = get("/v3/catalog/markets", {"event": eid, "limit": 2000})
        items = mk.get("items") if isinstance(mk, dict) else None
        if not items:
            last = {"eventId": eid, "game": f"{ev.get('away_team')} @ {ev.get('home_team')}", "error": _clip(mk)}
            tried += 1
            if tried < 4:
                continue
            return last
        ids = {}
        for m in items:
            ids[m.get("marketId")] = ("marketId", m.get("marketType"), m.get("strike"), None)
            for o in m.get("outcomes") or []:
                ids[o.get("outcomeId")] = ("outcomeId", m.get("marketType"), m.get("strike"), o.get("name"))
        hits = [{"feed": list(x[:4]), "is": ids.get(x[4])} for x in outs]
        top = sorted(items, key=lambda m: -(m.get("volume") or 0))[:1]
        out = {"game": f"{ev.get('away_team')} @ {ev.get('home_team')}", "sport": ev.get("sport_key"), "eventId": eid, "nMarkets": len(items),
               "types": sorted({str(m.get("marketType")) for m in items})[:80], "feedOutcomes": len(outs),
               "matched": sum(1 for h in hits if h["is"]), "sample": hits[:14], "event": _clip(get(f"/v3/catalog/events/{eid}"), 6)}
        if top:
            mid = top[0]["marketId"]
            out["liquid"] = {"market": top[0], "book": _clip(get(f"/v3/catalog/markets/{mid}/book"), 8),
                             "trades": _clip(get(f"/v3/catalog/markets/{mid}/trades", {"limit": 6}), 6)}
        return out
    return {"error": "no raw feed event with a Novig link"}


def probe(data_dir, log=print):
    """what the read-only key returns: catalog, one book, one tape (shapes only, to the private data repo)"""
    if not have_key():
        log("novig probe: no NOVIG_KEY_ID / NOVIG_PRIVATE_KEY secret yet")
        return None
    res = {"at": time.time(), "markets": _clip(get("/v3/catalog/markets", {"limit": 5})),
           "events": _clip(get("/v3/catalog/events", {"limit": 3})), "keys": _clip(get("/v3/keys"))}
    mk = res["markets"]
    rows = mk if isinstance(mk, list) else next((v for v in mk.values() if isinstance(v, list)), []) if isinstance(mk, dict) else []
    mid = next((m.get("marketId") for m in rows if isinstance(m, dict) and m.get("marketId")), None)
    if mid:
        res["book"] = _clip(get(f"/v3/catalog/markets/{mid}/book"), 6)
        res["trades"] = _clip(get(f"/v3/catalog/markets/{mid}/trades"), 5)
    for k in ("keys",):         # never keep key material beyond its scope and name
        if isinstance(res.get(k), (list, dict)):
            res[k] = json.loads(json.dumps(res[k]).replace(os.environ["NOVIG_KEY_ID"], "<key id>"))
    res["match"] = _match_probe(data_dir)
    os.makedirs(os.path.join(data_dir, "latest", "exch"), exist_ok=True)
    json.dump(res, open(os.path.join(data_dir, "latest", "exch", "novig_probe.json"), "w"), indent=1)
    err = {k: v.get("_error") for k, v in res.items() if isinstance(v, dict) and v.get("_error")}
    log(f"novig probe: {'errors ' + json.dumps(err) if err else 'catalog, book and tape read'}")
    return res
