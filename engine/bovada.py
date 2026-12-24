"""Bovada's own prices, read from the JSON its site loads (Dec 23; Vince: "Read page directly is ok if it works").

Unofficial: Bovada publishes no API. This reads, without signing in, the same public JSON a browser gets when it opens a game
page. GETs only, no account, no cookies kept; nothing is placed, changed or cancelled (CLAUDE.md rule). A few calls a run.

Why: the feed re-reads Bovada's props every few minutes at best (Dec 23: 42% of its prop quotes were 5+ minutes old at our
pulls), so an arb alert's Bovada leg could be a price Bovada had already moved. The feed gives the two things needed to read
the book itself with no matching: the game page (bookmaker link) and each outcome's own id (outcome sid).

  path_of(link)       the JSON path for a game page link
  outcomes(doc)       {outcome id: {dec, am, pt, desc}} from whatever the event JSON holds (found by shape, not by position)
  read(link, cache)   a game page's prices by outcome id (None = not readable from here): what the minute scan's re-check uses
  compare(ev, outs)   the feed's Bovada quotes for an event against the book's own: matched / same / moved, how old the moved were
  probe(data_dir)     mode bovprobe: can a run reach it at all, what comes back, and how far the feed is behind right now
"""
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

HOST = "https://www.bovada.lv"
BASE = "/services/sports/event/coupon/events/A/description"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Accept": "application/json, text/plain, */*", "Accept-Language": "en-US,en;q=0.9"}
GAP = 1.0                  # seconds between calls: a person clicking through pages, not a crawler
_last = [0.0]


def path_of(link):
    """https://www.bovada.lv/sports/basketball/nba/<slug> -> the event JSON's path (None when the link is not a game page)"""
    if not link or "/sports/" not in link:
        return None
    tail = link.split("/sports/", 1)[1].split("?")[0].strip("/")
    return f"{BASE}/{tail}" if tail.count("/") >= 2 else None


def get(path, params="lang=en", timeout=10):
    """(status, parsed JSON or None, bytes, seconds). status 0 = no answer (timeout, refused connection)"""
    wait = GAP - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    _last[0] = t0 = time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{HOST}{path}?{params}", headers=UA), timeout=timeout) as r:
            raw = r.read()
            try:
                return r.status, json.loads(raw.decode()), len(raw), round(time.time() - t0, 2)
            except Exception:
                return r.status, None, len(raw), round(time.time() - t0, 2)
    except urllib.error.HTTPError as e:
        return e.code, None, 0, round(time.time() - t0, 2)
    except Exception:
        return 0, None, 0, round(time.time() - t0, 2)


def _num(x):
    try:
        return float(x)
    except Exception:
        return None


def outcomes(doc):
    """every priced outcome in an event's JSON, by its id: {id: {dec, am, pt, desc}}. Found by shape (a dict with an id and a
    price that has a decimal), so a change in how Bovada nests its groups and markets does not break it"""
    out = {}
    def walk(x):
        if isinstance(x, dict):
            pr = x.get("price")
            if x.get("id") is not None and isinstance(pr, dict) and _num(pr.get("decimal")):
                out[str(x["id"])] = {"dec": _num(pr["decimal"]), "am": pr.get("american"), "pt": _num(pr.get("handicap")),
                                     "desc": x.get("description")}
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(doc)
    return out


def read(link, cache=None):
    """a game page's priced outcomes by id, or None when it can't be read from here (not a game page, refused, no prices).
    cache: a dict kept for one pass, so several legs on one game cost one call"""
    path = path_of(link)
    if not path:
        return None
    if cache is not None and path in cache:
        return cache[path]
    status, doc, _, _ = get(path)
    outs = (outcomes(doc) or None) if status == 200 and doc is not None else None
    if cache is not None:
        cache[path] = outs
    return outs


def compare(ev, outs, now=None):
    """the feed's Bovada quotes for one event (a raw Odds API event with sids) against the book's own prices: how many of the
    feed's outcome ids the book lists, how many prices agree (within 0.005 decimal), and for the ones that moved, how old the
    feed's quote was (minutes; its market's last_update)"""
    now = now or datetime.now(timezone.utc)
    rep = {"feed": 0, "matched": 0, "same": 0, "moved": 0, "gone": 0, "props": 0, "propsMoved": 0, "ptSame": 0, "ptDiff": 0, "ptNone": 0,
           "movedAge": [], "sameAge": []}
    for bm in (ev or {}).get("bookmakers") or []:
        if bm.get("key") != "bovada":
            continue
        for m in bm.get("markets") or []:
            upd = m.get("last_update") or bm.get("last_update")
            try:
                age = round((now - datetime.fromisoformat(upd.replace("Z", "+00:00"))).total_seconds() / 60, 1)
            except Exception:
                age = None
            prop = (m.get("key") or "").startswith("player_")
            for o in m.get("outcomes") or []:
                if o.get("sid") is None or not o.get("price"):
                    continue
                rep["feed"] += 1
                b = outs.get(str(o["sid"]))
                if b is None:
                    rep["gone"] += 1
                    continue
                rep["matched"] += 1
                rep["props"] += prop
                if o.get("point") is not None:          # does the book's own number for this id agree with the feed's (sign included)
                    rep["ptNone" if b.get("pt") is None else "ptSame" if abs(b["pt"] - o["point"]) < 0.01 else "ptDiff"] += 1
                if abs(b["dec"] - o["price"]) <= 0.005:
                    rep["same"] += 1
                    if age is not None:
                        rep["sameAge"].append(age)
                else:
                    rep["moved"] += 1
                    rep["propsMoved"] += prop
                    if age is not None:
                        rep["movedAge"].append(age)
    return rep


def _med(v):
    v = sorted(v)
    return None if not v else v[len(v) // 2] if len(v) % 2 else round((v[len(v) // 2 - 1] + v[len(v) // 2]) / 2, 1)


def probe(data_dir, log=print, max_events=4):
    """mode bovprobe. Reads up to max_events NBA game pages named by the newest raw feed payloads, compares them with the feed
    and writes latest/exch/bovada_probe.json (private data repo). The log gets statuses and counts only"""
    import glob
    now = datetime.now(timezone.utc)
    rep = {"at": now.isoformat(), "events": [], "ok": 0}
    evs = []
    for fn in glob.glob(os.path.join(data_dir, "latest", "raw", "event_*.json")):
        try:
            ev = json.load(open(fn))
        except Exception:
            continue
        link = next((bm.get("link") for bm in ev.get("bookmakers") or [] if bm.get("key") == "bovada"), None)
        if ev.get("sport_key") == "basketball_nba" and path_of(link) and (ev.get("commence_time") or "") > now.strftime("%Y-%m-%dT%H:%M:%SZ"):
            evs.append((ev.get("commence_time"), ev, link))
    evs.sort(key=lambda x: x[0])
    tot = {"feed": 0, "matched": 0, "same": 0, "moved": 0, "gone": 0, "props": 0, "propsMoved": 0, "ptSame": 0, "ptDiff": 0, "ptNone": 0}
    moved_age, same_age = [], []
    for _, ev, link in evs[:max_events]:
        status, doc, size, secs = get(path_of(link))
        outs = outcomes(doc) if doc is not None else {}
        cmp_ = compare(ev, outs) if outs else None
        row = {"status": status, "bytes": size, "secs": secs, "outcomes": len(outs), "top": type(doc).__name__,
               "keys": sorted(doc[0].keys())[:20] if isinstance(doc, list) and doc and isinstance(doc[0], dict) else
                       sorted(doc.keys())[:20] if isinstance(doc, dict) else None}
        if cmp_:
            moved_age += cmp_.pop("movedAge")
            same_age += cmp_.pop("sameAge")
            row["cmp"] = cmp_
            for k in tot:
                tot[k] += cmp_[k]
            rep["ok"] += 1
        rep["events"].append(row)
        log(f"bovada probe: game page {status}, {size:,} bytes in {secs}s, {len(outs)} priced outcomes"
            + (f"; feed {cmp_['feed']} quotes, {cmp_['matched']} found by id, {cmp_['moved']} at another price" if cmp_ else ""))
        if status in (403, 429, 451, 0):         # refused from here: no point knocking again
            break
    rep["total"] = dict(tot, movedAgeMed=_med(moved_age), sameAgeMed=_med(same_age), nGames=len(evs))
    os.makedirs(os.path.join(data_dir, "latest", "exch"), exist_ok=True)
    json.dump(rep, open(os.path.join(data_dir, "latest", "exch", "bovada_probe.json"), "w"), indent=1)
    if not evs:
        log("bovada probe: no upcoming NBA game with a Bovada page link in latest/raw")
    elif rep["ok"]:
        log(f"bovada probe: {rep['ok']} game(s) read; feed quotes {tot['feed']}, found by id {tot['matched']}, same price {tot['same']}, "
            f"another price {tot['moved']} (props {tot['propsMoved']} of {tot['props']}); line numbers same {tot['ptSame']}, different {tot['ptDiff']}, none {tot['ptNone']}; feed age of the moved ones, median {_med(moved_age)} min, "
            f"of the unchanged {_med(same_age)} min")
    else:
        log("bovada probe: not readable from this runner")
    return rep
