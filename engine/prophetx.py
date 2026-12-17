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
GAP = 1.15
_last = [0.0]


def mode():
    if os.environ.get("PROPHETX_DATA_KEY"):
        return "data"
    if os.environ.get("PROPHETX_ACCESS_KEY") and os.environ.get("PROPHETX_SECRET_KEY"):
        return "trading"
    return None


def _req(path, params=None, headers=None, body=None, timeout=8):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    hdr = {"Accept": "application/json", "User-Agent": "slate-ledger (read-only)", **(headers or {})}
    data = json.dumps(body).encode() if body is not None else None
    if data:
        hdr["Content-Type"] = "application/json"
    wait = GAP - (time.time() - _last[0])        # ProphetX allows one request a second
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.time()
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
    """from a raw feed event: (ProphetX event id from the bookmaker link, [(market key, outcome, point, description, lineID, price)])"""
    bm = next((b for b in ev.get("bookmakers") or [] if b.get("key") == "prophetx"), None)
    if not bm:
        return None, []
    tail = (bm.get("link") or "").split("?")[0].rstrip("/").split("-")[-1]
    outs = []
    for m in bm.get("markets") or []:
        for o in m.get("outcomes") or []:
            lk = o.get("link") or ""
            lid = lk.split("lineID=")[1].split("&")[0] if "lineID=" in lk else None
            outs.append((m.get("key"), o.get("name"), o.get("point"), o.get("description"), lid, o.get("price")))
    return (int(tail) if tail.isdigit() else None), outs


def _find(x, want, path="", out=None):
    """every place a value from `want` appears in a response: {value: path}"""
    out = {} if out is None else out
    if isinstance(x, dict):
        for k, v in x.items():
            _find(v, want, f"{path}.{k}", out)
    elif isinstance(x, list):
        for v in x:
            _find(v, want, path + "[]", out)
    elif x in want:
        out.setdefault(x, path)
    return out


def _match_probe(data_dir, hdr, p4):
    """do the feed's ProphetX line ids appear in the event's markets, and under which field? one board event"""
    for ev in _upcoming(data_dir):
        eid, outs = feed_ids(ev)
        lids = {x[4] for x in outs if x[4]}
        if not eid or not lids:
            continue
        mk = _req(p4 + "/get_markets", {"event_id": eid}, headers=hdr)
        found = _find(mk, lids)
        markets = ((mk.get("data") or {}).get("markets") or []) if isinstance(mk, dict) else []
        one = next((m for m in markets if m.get("type") in ("spread", "total", "moneyline") and m.get("selections")), None)
        return {"game": f"{ev.get('away_team')} @ {ev.get('home_team')}", "sport": ev.get("sport_key"), "eventId": eid, "feedLines": len(lids),
                "found": len(found), "paths": sorted(set(found.values()))[:10], "nMarkets": len(markets),
                "types": sorted({f"{m.get('type')}|{m.get('sub_type')}|{m.get('name')}" for m in markets})[:80],
                "feedSample": [list(x) for x in outs[:6]], "market": _clip(one, 8) if one else _clip(mk, 4)}
    return {"error": "no raw feed event with ProphetX line ids"}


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
    res["match"] = _match_probe(data_dir, hdr, p4)
    os.makedirs(os.path.join(data_dir, "latest", "exch"), exist_ok=True)
    json.dump(res, open(os.path.join(data_dir, "latest", "exch", "prophetx_probe.json"), "w"), indent=1)
    err = {k: v.get("_error") for k, v in res.items() if isinstance(v, dict) and v.get("_error")}
    log(f"prophetx probe ({res['mode']}): {'errors ' + json.dumps(err) if err else 'tournaments, events and markets read'}")
    return res


def implied(am):
    return 100 / (am + 100) if am > 0 else -am / (-am + 100)


def markets(event_id):
    """one event's markets with every side's ladder, or None. One request (a second apart)."""
    hdr, _, p4 = _auth()
    if not hdr:
        return None
    d = _req(p4 + "/get_markets", {"event_id": event_id}, headers=hdr)
    return ((d.get("data") or {}).get("markets")) if isinstance(d, dict) and not d.get("_error") else None


def ladders(mkts):
    """{strike_id: {"lv": [(implied chance the taker pays, $1 contracts on offer)], "tfq": the market's matched total}}.
    A side's ladder is what a taker can get on it: quantity = the taker's possible win, value = the taker's stake,
    so quantity + value is the payout, i.e. $1 contracts. The best maker bid on a side = 1 - the other side's best."""
    out = {}
    for m in mkts or []:
        for box in [m] + list(m.get("market_strikes") or []):
            tfq = box.get("total_filled_quantity", m.get("total_filled_quantity"))
            for side in box.get("selections") or []:
                for lv in side or []:
                    sid = lv.get("strike_id")
                    try:
                        row = (implied(float(lv["price"])), float(lv.get("quantity") or 0) + float(lv.get("value") or 0))
                    except Exception:
                        continue
                    if sid:
                        out.setdefault(sid, {"lv": [], "tfq": tfq})["lv"].append(row)
    for v in out.values():
        v["lv"].sort()
    return out


def all_markets(x):
    """every market dict in a response of any shape (one event's list, or many events keyed or listed)"""
    out = []

    def walk(v):
        if isinstance(v, dict):
            if "selections" in v or "market_strikes" in v:
                out.append(v)
            else:
                for w in v.values():
                    walk(w)
        elif isinstance(v, list):
            for w in v:
                walk(w)
    walk(x)
    return out


def markets_many(event_ids):
    """many events' markets in one request (up to 60 ids), as a flat list, or None"""
    hdr, _, p4 = _auth()
    if not hdr or not event_ids:
        return None
    d = _req(p4 + "/get_multiple_markets", {"event_ids": ",".join(str(i) for i in event_ids[:60])}, headers=hdr, timeout=15)
    if not isinstance(d, dict) or d.get("_error"):
        return None
    return all_markets(d)
