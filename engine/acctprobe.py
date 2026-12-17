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


def run(data_dir, log=print):
    res = {"at": time.time(), "kalshi": kalshi_probe(), "polymarket": poly_probe()}
    os.makedirs(os.path.join(data_dir, "latest", "exch"), exist_ok=True)
    json.dump(res, open(os.path.join(data_dir, "latest", "exch", "acct_probe.json"), "w"), indent=1)
    for v in ("kalshi", "polymarket"):
        r = res[v]
        if not r.get("key"):
            log(f"acct probe {v}: no key")
        elif r.get("keyError"):
            log(f"acct probe {v}: key did not load ({r['keyError'].split(':')[0]})")
        else:
            rt = r.get("routes") or {}
            log(f"acct probe {v}: " + ", ".join(f"{p.split('/')[-1]} {s['status']}" + (f" ({s['rows']} rows)" if s.get("rows") is not None else "") for p, s in rt.items()))
    return res
