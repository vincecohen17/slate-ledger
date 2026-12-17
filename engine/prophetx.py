"""ProphetX's own API, read-only (Dec 16).

Two ways in, whichever secret exists:
  PROPHETX_DATA_KEY                      the Market Data (affiliate) key: read-only by design. Sent as the Authorization
                                         header with no Bearer prefix. /affiliate/get_tournaments, /affiliate/get_sport_events,
                                         /v4/affiliate/get_markets?event_id=
  PROPHETX_ACCESS_KEY + PROPHETX_SECRET_KEY   a Trading API token: POST /auth/login -> access_token (about 20 min), then
                                         Authorization: Bearer. /mm/get_tournaments, /mm/get_sport_events,
                                         /v4/mm/get_markets?event_id=. That token CAN trade; this module only reads, and
                                         nothing in the engine places, changes or cancels an order.
Base https://cash.api.prophetx.co/partner. The feed's bet links carry ProphetX's line ids (build: prices[o].lid).
"""
import json
import os
import time
import urllib.parse
import urllib.request

BASE = "https://cash.api.prophetx.co/partner"
_tok = {}


def mode():
    if os.environ.get("PROPHETX_DATA_KEY"):
        return "data"
    if os.environ.get("PROPHETX_ACCESS_KEY") and os.environ.get("PROPHETX_SECRET_KEY"):
        return "trading"
    return None


def _req(path, params=None, headers=None, body=None, timeout=15):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    hdr = {"Accept": "application/json", "User-Agent": "slate-ledger (read-only)", **(headers or {})}
    data = json.dumps(body).encode() if body is not None else None
    if data:
        hdr["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=hdr, data=data), timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"_error": e.code, "_body": e.read()[:400].decode("utf-8", "replace")}
    except Exception as e:
        return {"_error": type(e).__name__, "_body": str(e)[:200]}


def _auth():
    if mode() == "data":
        return {"Authorization": os.environ["PROPHETX_DATA_KEY"]}, "/affiliate", "/v4/affiliate"
    if _tok.get("t") and time.time() - _tok["at"] < 15 * 60:
        return {"Authorization": "Bearer " + _tok["t"]}, "/mm", "/v4/mm"
    d = _req("/auth/login", body={"access_key": os.environ["PROPHETX_ACCESS_KEY"], "secret_key": os.environ["PROPHETX_SECRET_KEY"]})
    t = ((d.get("data") or {}).get("access_token")) if isinstance(d, dict) else None
    if not t:
        return None, "/mm", "/v4/mm"
    _tok.update(t=t, at=time.time())
    return {"Authorization": "Bearer " + t}, "/mm", "/v4/mm"


def _clip(x, n=3):
    if isinstance(x, list):
        return [_clip(v, n) for v in x[:n]]
    if isinstance(x, dict):
        return {k: _clip(v, n) for k, v in list(x.items())[:40]}
    return x


def probe(data_dir, log=print):
    """what the key returns: tournaments, events, one event's markets (shapes only, to the private data repo)"""
    if not mode():
        log("prophetx probe: no PROPHETX_DATA_KEY or PROPHETX_ACCESS_KEY / PROPHETX_SECRET_KEY secret yet")
        return None
    hdr, p1, p4 = _auth()
    if not hdr:
        log("prophetx probe: login failed (check the access and secret key)")
        return None
    res = {"at": time.time(), "mode": mode(), "tournaments": _clip(_req(p1 + "/get_tournaments", headers=hdr), 5)}
    ev = _req(p1 + "/get_sport_events", headers=hdr)
    res["events"] = _clip(ev, 3)

    def first_id(x):
        if isinstance(x, dict):
            for k in ("event_id", "id"):
                if isinstance(x.get(k), (int, str)) and "name" in x or k == "event_id" and x.get(k):
                    return x[k]
            for v in x.values():
                r = first_id(v)
                if r:
                    return r
        if isinstance(x, list):
            for v in x[:5]:
                r = first_id(v)
                if r:
                    return r
        return None
    eid = first_id(ev)
    if eid:
        res["eventId"] = eid
        res["markets"] = _clip(_req(p4 + "/get_markets", {"event_id": eid}, headers=hdr), 4)
    os.makedirs(os.path.join(data_dir, "latest", "exch"), exist_ok=True)
    json.dump(res, open(os.path.join(data_dir, "latest", "exch", "prophetx_probe.json"), "w"), indent=1)
    err = {k: v.get("_error") for k, v in res.items() if isinstance(v, dict) and v.get("_error")}
    log(f"prophetx probe ({res['mode']}): {'errors ' + json.dumps(err) if err else 'tournaments, events and markets read'}")
    return res
