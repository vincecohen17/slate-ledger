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


def get(path, params=None, timeout=15):
    """a signed GET; returns the parsed body or {"_error": code, "_body": text}"""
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
    os.makedirs(os.path.join(data_dir, "latest", "exch"), exist_ok=True)
    json.dump(res, open(os.path.join(data_dir, "latest", "exch", "novig_probe.json"), "w"), indent=1)
    err = {k: v.get("_error") for k, v in res.items() if isinstance(v, dict) and v.get("_error")}
    log(f"novig probe: {'errors ' + json.dumps(err) if err else 'catalog, book and tape read'}")
    return res
