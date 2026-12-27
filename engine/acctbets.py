"""Bets logged by themselves from the exchanges' own account reads (Dec 27, Vince: "Build it for all of them").

Stage 1, this file: a DRY RUN. It reads his fills with the keys' GET routes only (nothing is placed, changed or cancelled,
and nothing is written to the ledger), turns each venue's rows into one shape, names each fill from the board's quotes
(which carry every venue's own market id), and reports what it would log against the bets already logged by hand:

  fill   {venue, id, key (the venue's id for the side bought), stake (all-in dollars), pay (what a win returns), at, result}
  index  {(venue, key): the bet's name as the ledger names it (gameId, market, side, own point, player, team, label, fair)}
  report {rows [{venue, id, at, stake, pay, what: matched | new | unmapped, hand?, doc?}], counts {venue: {what: n}}}

mode exchprobe writes the report to the private data repo latest/exch/acctbets_dry.json; the log prints counts only.
Stage 2 (Dec 27, later the same day; sync below): each run reads the fills, and one that no logged bet accounts for is
written to Firestore bets/auto-<venue>-<fill id> once (source "auto"), named from the board, and graded like any other bet.
A venue's first read only marks the fills already there. A bet logged by hand wins over the engine's copy: before (the fill
is matched to it), in the inbox (twin), or after (the hourly look removes the engine's own copy, never his). Fills whose
market has left the board are counted and listed in the state file, not guessed. Not covered: Novig Parlay+ parlays (not in
its fills route), sales that close a position, and promo details, which a fill does not carry. Switch: data repo
config/acctbets.json {"off": true}.

Routes (all answered 200 on Dec 27): Kalshi /portfolio/fills; Polymarket US /v1/portfolio/activities; Novig
/v3/portfolio/fills (a management key may read it; rows sit under the subaccount id); ProphetX /v2/mm/get_wager_histories
with from / to in unix seconds.
"""
import json
import os
import time
from datetime import datetime, timedelta, timezone

import build
import config as C
import oddsmath as M

VENUES = ("kalshi", "novig", "prophetx", "polymarket_us")
DUST = 0.25                 # a fill under this many dollars is an order barely touched, not a bet
PIECES_MIN = 5              # ProphetX wagers on one line this close together are one order filled in pieces
NEAR_MIN = 30               # an unnamed fill matches a hand-logged bet by stake within this many minutes


def _f(x):
    try:
        return float(x)
    except Exception:
        return 0.0


def _iso(ts):
    """epoch seconds or milliseconds -> ISO Z"""
    ts = float(ts)
    return datetime.fromtimestamp(ts / 1000 if ts > 1e11 else ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _z(s):
    return (s or "")[:19] + "Z" if s else None


def fills_prophetx(body):
    out = []
    for w in ((body or {}).get("data") or {}).get("wagers") or []:
        st, odds = _f(w.get("matched_stake")), _f(w.get("odds"))
        if st <= 0 or not odds or not w.get("line_id"):
            continue
        dec = 1 + odds / 100 if odds > 0 else 1 + 100 / -odds
        ws = (w.get("winning_status") or "").lower()
        out.append({"venue": "prophetx", "id": w.get("wager_id"), "key": w["line_id"], "stake": st, "pay": st * dec, "at": _z(w.get("created_at")),
                    "result": ws if ws in ("won", "lost", "void", "push") else None})
    # one order that filled in pieces shows as several wagers on the same line seconds apart: one bet (Dec 27 dry run: a $49.23
    # order read as three fills of $35.80, $12.62 and $0.81, none of which matched the bet logged by hand)
    bets = []
    for f in sorted(out, key=lambda f: (f["key"], f["at"] or "")):
        b = bets[-1] if bets else None
        if b and b["key"] == f["key"] and _mins(b["at"] or "", f["at"] or "") <= PIECES_MIN and b["result"] == f["result"]:
            b["stake"], b["pay"] = b["stake"] + f["stake"], b["pay"] + f["pay"]
        else:
            bets.append(dict(f))
    return sorted(({**b, "stake": round(b["stake"], 2)} for b in bets if b["stake"] >= DUST), key=lambda b: b["at"] or "")


def fills_novig(body):
    """rows sit under the subaccount id; fills of one order are one bet"""
    by = {}
    for sub in (body or {}).values():
        for f in (sub or {}).get("items") or [] if isinstance(sub, dict) else []:
            if not f.get("outcomeId"):
                continue
            o = by.setdefault(f.get("orderId") or f.get("fillId"), {"venue": "novig", "id": f.get("orderId") or f.get("fillId"), "key": f["outcomeId"],
                                                                    "stake": 0.0, "pay": 0.0, "at": _iso(f["ts"]), "result": None})
            o["stake"] += _f(f.get("cost")) + _f(f.get("fee"))
            o["pay"] += _f(f.get("qty")) * 0.01
    return [dict(o, pay=round(o["pay"], 4)) for o in by.values() if o["stake"] >= DUST]


def fills_kalshi(body):
    by = {}
    for f in (body or {}).get("fills") or []:
        if f.get("action") != "buy":            # a sale closes a position: not handled yet
            continue
        side, n = f.get("side") or "yes", _f(f.get("count_fp") or f.get("count"))
        key = f"{f.get('ticker') or f.get('market_ticker')}:{side}"
        o = by.setdefault((f.get("order_id") or f.get("fill_id"), key), {"venue": "kalshi", "id": f.get("order_id") or f.get("fill_id"), "key": key, "stake": 0.0,
                                                                         "pay": 0.0, "at": _z(f.get("created_time")), "result": None})
        o["stake"] += n * _f(f.get(f"{side}_price_dollars")) + _f(f.get("fee_cost"))
        o["pay"] += n
    return [o for o in by.values() if o["stake"] >= DUST]


def fills_polymarket(body):
    """trades that bought a side. Assumed until the dry run confirms it against his hand-logged bets: lastPx is the long
    side's price (a short costs 1 - it) and the fee is the app's taker fee (rows carry est: true)"""
    by = {}
    for a in (body or {}).get("activities") or []:
        if a.get("type") != "ACTIVITY_TYPE_TRADE":
            continue
        t = a.get("trade") or {}
        ex = t.get("aggressorExecution") or t.get("passiveExecution") or {}
        o = ex.get("order") or {}
        intent = o.get("intent") or ""
        if not o.get("marketSlug") or not intent.startswith("ORDER_INTENT_BUY"):
            continue
        long = intent.endswith("LONG")
        sh, px = _f(ex.get("lastShares") or t.get("qty")), _f((ex.get("lastPx") or t.get("price") or {}).get("value"))
        if sh <= 0 or not 0 < px < 1:
            continue
        key = f"{o['marketSlug']}:{'long' if long else 'short'}"
        r = by.setdefault((o.get("id"), key), {"venue": "polymarket_us", "id": o.get("id") or t.get("id"), "key": key, "stake": 0.0, "pay": 0.0,
                                               "at": _z(o.get("insertTime") or o.get("createTime")), "result": None, "est": True})
        r["stake"] += sh * M.all_in_prob(px if long else 1 - px, "polymarket")
        r["pay"] += sh
    return [r for r in by.values() if r["stake"] >= DUST]


def index(game_docs, prop_docs):
    """every exchange quote on the board, by the venue's own id: build.edges names a bet the way the ledger does, so take
    its naming for every quote (stale ones too) with the edge bar switched off"""
    def quote(q):           # a saved board past 70 MB has dropped each quote's repeated labels (parts.fit_docs): put them back
        b = C.book(q["book"])
        return {**q, "stale": False, "venue": True, "name": q.get("name") or b.get("name") or q["book"], "kind": q.get("kind") or b.get("kind")}

    def fresh(docs, rows_key):
        return [{**d, rows_key: [{**l, "quotes": [quote(q) for q in l.get("quotes") or [] if q.get("book") in VENUES]} for l in d.get(rows_key) or []]}
                for d in docs or []]
    out = {}
    for e in build.edges(fresh(game_docs, "lines"), fresh(prop_docs, "rows"), min_edge=-9, min_weight=0):
        v = e.get("book")
        k = {"kalshi": e.get("kt"), "novig": e.get("nid"), "prophetx": e.get("lid"), "polymarket_us": e.get("pm")}.get(v)
        if k and (v, k) not in out:
            out[(v, k)] = {a: e.get(a) for a in ("gameId", "league", "commence", "matchup", "market", "side", "point", "player", "team", "label", "fair")}
    return out


def to_doc(fill, spec):
    """the ledger's bet for a named fill (the shape fixes/new.json docs have)"""
    dec = fill["pay"] / fill["stake"]
    at = fill["at"]
    day = (datetime.fromisoformat(at.replace("Z", "+00:00")) - timedelta(hours=8)).strftime("%Y-%m-%d")
    name = {k: spec.get(k) for k in ("gameId", "league", "commence", "matchup", "market", "side", "point", "player", "team", "label")}
    live = bool(spec.get("commence")) and at >= spec["commence"]          # bought after the start: a live bet (no score or clock known)
    return {"id": f"auto-{fill['venue']}-{fill['id']}", "createdAt": at, "date": day, "promoId": None, "boostIn": False, "live": live, "liveState": None,
            "status": "pending", **name, "leagues": [spec.get("league")], "fairAtLog": spec.get("fair"), "source": "auto", "auto_log": True, "pickId": None,
            "venue": fill["venue"], "venueName": C.book(fill["venue"]).get("name") or fill["venue"], "dec": round(dec, 4), "am": M.american_from_decimal(dec),
            "stake": round(fill["stake"], 2), "legs": [{**name, "fair": spec.get("fair")}],
            "note": f"Logged by itself from {C.book(fill['venue']).get('name') or fill['venue']}'s own record of the fill."}


def _mk(m):
    return (m or "").replace("_alternate", "").replace("alternate_", "")


def _mins(a, b):
    try:
        return abs((datetime.fromisoformat(a.replace("Z", "+00:00")) - datetime.fromisoformat(b.replace("Z", "+00:00"))).total_seconds()) / 60
    except Exception:
        return 1e9


def match(fill, spec, hand, used=()):
    """the id of the hand-logged bet this fill is, or None. Named fill: same venue and the same bet (game, market, side, number,
    player), whatever the stake. Unnamed (its market has left the board): same venue, stake within 2% and logged within
    NEAR_MIN minutes of the fill."""
    for b in hand or []:
        if b.get("venue") != fill["venue"] or b.get("id") in used:
            continue
        if spec:
            if (b.get("gameId"), _mk(b.get("market")), b.get("side"), b.get("point"), b.get("player") or None) == \
               (spec.get("gameId"), _mk(spec.get("market")), spec.get("side"), spec.get("point"), spec.get("player") or None):
                return b["id"]
        elif abs(_f(b.get("stake")) - fill["stake"]) <= 0.02 * max(fill["stake"], 1) and _mins(b.get("createdAt") or "", fill.get("at") or "") <= NEAR_MIN:
            return b["id"]
    return None


def report(fills, idx, hand):
    rows, counts, used = [], {}, set()
    for f in fills:
        spec = idx.get((f["venue"], f["key"]))
        h = match(f, spec, hand, used)
        what = "matched" if h else "new" if spec else "unmapped"
        if h:
            used.add(h)
        rows.append({"venue": f["venue"], "id": f["id"], "at": f.get("at"), "stake": round(f["stake"], 2), "pay": round(f["pay"], 2), "what": what,
                     **({"label": spec["label"]} if spec else {}), **({"hand": h} if h else {}), **({"doc": to_doc(f, spec)} if what == "new" else {}),
                     **({"est": True} if f.get("est") else {})})
        counts.setdefault(f["venue"], {})
        counts[f["venue"]][what] = counts[f["venue"]].get(what, 0) + 1
    return {"rows": rows, "counts": counts}


# ---- stage 2: write what the dry run called "new"
READ_MIN, DUP_MIN, DAYS = 4, 60, 3
_NAME = ("gameId", "market", "side", "point", "player")


def _name(b):
    return (b.get("gameId"), _mk(b.get("market")), b.get("side"), b.get("point"), b.get("player") or None)


def _fk(f):
    return f"{f['venue']}:{f['id']}"


def pending(fills, state):
    """a fill from a venue already seeded that the state has not dealt with (only then is the ledger read)"""
    seeded, on = set((state or {}).get("seeded") or []), (state or {}).get("onAt")
    done = (state or {}).get("done") or {}
    return any(_fk(f) not in done and (f["venue"] in seeded or (on and seeded and (f.get("at") or "") >= on)) for f in fills or [])


def plan(fills, idx, state, recent, read=VENUES):
    """-> (bets to create, the new state). state = {seeded [venues], done {venue:fill id -> seed | hand:<bet id> | <auto bet id> |
    unmapped}, made [{id, venue, at, stake, + the bet's name}], unmapped [{venue, stake, pay, at}]}; recent = the ledger's bets of
    the last days (his and the engine's); read = the venues whose fills were read this time. A venue's first read seeds: its
    fills are marked, nothing is logged. After that each new fill is his hand-logged bet (one fill a hand bet), a new bet,
    or unmapped."""
    st = dict(state or {})
    st.update(seeded=sorted(st.get("seeded") or []), done=dict(st.get("done") or {}), made=list(st.get("made") or []), unmapped=list(st.get("unmapped") or []))
    new_v = [v for v in read if v not in st["seeded"]]
    for f in fills:           # a first read marks the fills from before the switch-on (onAt; none yet = this is it); later ones are bets to handle
        if f["venue"] in new_v and (not st.get("onAt") or (f.get("at") or "") < st["onAt"]):
            st["done"].setdefault(_fk(f), "seed")
    st["seeded"] = sorted(set(st["seeded"]) | set(new_v))
    hand = [b for b in recent or [] if b.get("source") != "auto" and not str(b.get("id") or "").startswith("auto-")]
    used = {v[5:] for v in st["done"].values() if isinstance(v, str) and v.startswith("hand:")}
    docs = []
    for f in sorted((f for f in fills if _fk(f) not in st["done"] and f["venue"] in st["seeded"]), key=lambda f: f.get("at") or ""):
        spec = idx.get((f["venue"], f["key"]))
        h = match(f, spec, hand, used)
        if h:
            used.add(h)
            st["done"][_fk(f)] = "hand:" + h
        elif spec:
            doc = to_doc(f, spec)
            docs.append(doc)
            st["done"][_fk(f)] = doc["id"]
            st["made"].append({"id": doc["id"], "venue": f["venue"], "at": f.get("at"), "stake": doc["stake"], **{k: spec.get(k) for k in _NAME}})
        else:
            st["done"][_fk(f)] = "unmapped"
            st["unmapped"].append({"venue": f["venue"], "stake": round(f["stake"], 2), "pay": round(f["pay"], 2), "at": f.get("at")})
    st["done"] = dict(list(st["done"].items())[-800:])
    st["made"], st["unmapped"] = st["made"][-200:], st["unmapped"][-50:]
    return docs, st


def twin(doc, made):
    """the id of the engine's own copy of a single bet about to be (or just) logged by hand: the same venue and bet, about
    the same stake (a second bet on the same thing has its own stake). Parlays and unnamed bets have none."""
    if not doc.get("market") or len(doc.get("legs") or []) > 1:
        return None
    st = _f(doc.get("stake"))
    for m in reversed(made or []):
        if m.get("venue") == doc.get("venue") and _name(m) == _name(doc) and abs(_f(m.get("stake")) - st) <= max(0.02 * st, 0.05):
            return m["id"]
    return None


def dupes(recent, made):
    """[(the engine's copy, his bet)]: bets he logged by hand that the engine had already logged from the fill"""
    ids, out, seen = {b.get("id") for b in recent or []}, [], set()
    for b in recent or []:
        if b.get("source") == "auto" or str(b.get("id") or "").startswith("auto-"):
            continue
        t = twin(b, [m for m in made or [] if m["id"] not in seen])
        if t and t in ids:
            seen.add(t)
            out.append((t, b["id"]))
    return out


def _recent(db, data_dir, since):
    """the ledger's bets since then: Firestore (his and the engine's) plus the inbox's entries not applied yet"""
    out = {s.id: {**(s.to_dict() or {}), "id": s.id} for s in db.collection("bets").where("createdAt", ">=", since).stream()}
    try:
        for e in json.load(open(os.path.join(data_dir, "fixes", "new.json"))):
            d = e.get("doc") or {}
            if e.get("op") == "bet" and (d.get("createdAt") or "") >= since and d.get("id") and d["id"] not in out:
                out[d["id"]] = d
    except Exception:
        pass
    return list(out.values())


def sync(db, data_dir, now=None, log=print, fills=None, idx=None):
    """one pass (each auto / refresh / rebuild run, at most every READ_MIN minutes): the number of bets written, None when
    it did not run. fills / idx are handed in by the tests; a run reads them (GETs only) and names from the saved board."""
    if not db:
        return None
    try:
        if json.load(open(os.path.join(data_dir, "config", "acctbets.json"))).get("off"):
            return None
    except Exception:
        pass
    now = now or datetime.now(timezone.utc)
    iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
    fn = os.path.join(data_dir, "latest", "acctbets_state.json")
    try:
        st = json.load(open(fn))
    except Exception:
        st = {}
    if st.get("readAt") and _mins(st["readAt"], iso(now)) < READ_MIN:
        return None
    since, read = iso(now - timedelta(days=DAYS)), list(VENUES)
    if fills is None:
        fills, read = [], []
        for v, rd, parse in READS:
            try:
                body = rd()
                if body is not None:
                    read.append(v)
                    fills += [f for f in parse(body) if (f.get("at") or "") >= since]
            except Exception as e:
                log(f"acct bets: {v} not read ({type(e).__name__})")
    st["readAt"] = iso(now)
    st.setdefault("onAt", iso(now))
    recent = None
    if pending(fills, st):
        recent = _recent(db, data_dir, since)
        if idx is None:
            def load(name, key):
                try:
                    d = json.load(open(os.path.join(data_dir, "latest", name)))
                    return d if isinstance(d, list) else d.get(key) or []
                except Exception:
                    return []
            idx = index(load("board.json", "games"), load("props.json", "docs"))
    before, was = dict(st.get("done") or {}), list(st.get("seeded") or [])
    docs, st = plan(fills, idx or {}, st, recent or [], read=read)
    if st["seeded"] != was:
        log(f"acct bets: first read of {', '.join(v for v in st['seeded'] if v not in was)}: "
            f"{len([1 for k, v in st['done'].items() if v == 'seed' and k not in before])} fill(s) already there marked, none logged")
    wrote = 0
    for d in docs:
        try:
            ref = db.document(f"bets/{d['id']}")
            if not ref.get().exists:
                ref.set(d)
                wrote += 1
        except Exception as e:
            log(f"acct bets: a bet was not written ({type(e).__name__})")
            st["done"].pop(next((k for k, v in st["done"].items() if v == d["id"]), None), None)       # try it again next time
            st["made"] = [m for m in st["made"] if m["id"] != d["id"]]
    # his own log of a bet the engine already logged: the engine's copy goes. Looked for when the ledger was read anyway,
    # else every DUP_MIN minutes while a recent auto bet exists
    young = [m for m in st["made"] if _mins(m.get("at") or "", iso(now)) < 12 * 60]
    if recent is not None or (young and _mins(st.get("dupAt") or "2000-01-01T00:00:00Z", iso(now)) >= DUP_MIN):
        try:
            recent = recent if recent is not None else _recent(db, data_dir, since)
            st["dupAt"] = iso(now)
            gone = dupes(recent, st["made"])
            for auto_id, hand_id in gone:
                db.document(f"bets/{auto_id}").delete()
                for k, v in list(st["done"].items()):
                    if v == auto_id:
                        st["done"][k] = "hand:" + hand_id
                st["made"] = [m for m in st["made"] if m["id"] != auto_id]
            if gone:
                log(f"acct bets: {len(gone)} bet(s) also logged by hand: the engine's own copy removed")
        except Exception as e:
            log(f"acct bets: duplicate check failed ({type(e).__name__})")
    os.makedirs(os.path.dirname(fn), exist_ok=True)
    json.dump(st, open(fn, "w"), indent=1)
    new = [v for k, v in st["done"].items() if k not in before and v != "seed"]
    if new:
        log(f"acct bets: {len(new)} new fill(s): {wrote} logged, {len([v for v in new if v.startswith('hand:')])} already logged by hand, "
            f"{len([v for v in new if v == 'unmapped'])} not named (market off the board)")
    return wrote


# ---- the reads (signed GETs; each returns its body or None)
def read_prophetx(days=3):
    import prophetx
    if prophetx.mode() != "trading":
        return None
    hdr, mm, _ = prophetx._auth()
    if not hdr:
        return None
    now = int(time.time())
    d = prophetx._req("/v2" + mm + "/get_wager_histories", {"from": now - days * 86400, "to": now, "limit": 200}, headers=hdr)
    return None if isinstance(d, dict) and d.get("_error") else d


def read_novig():
    import novig
    if not novig.have_key():
        return None
    d = novig._get("/v3/portfolio/fills", {"limit": 200}, 8)
    return None if isinstance(d, dict) and d.get("_error") else d


def read_kalshi():
    import acctprobe as A
    kid, pem = os.environ.get("KALSHI_KEY_ID"), os.environ.get("KALSHI_PRIVATE_KEY")
    if not (kid and pem):
        return None
    for h in A.KALSHI_HOSTS:
        st, body = A._fetch(h + A.KALSHI_ROOT + "/portfolio/fills?limit=200", A.kalshi_headers(kid.strip(), pem, "/portfolio/fills"))
        if st == 200 and isinstance(body, dict):
            return body
    return None


def read_polymarket():
    import acctprobe as A
    kid, sec = os.environ.get("POLYMARKET_KEY_ID"), os.environ.get("POLYMARKET_SECRET_KEY")
    if not (kid and sec):
        return None
    path = "/v1/portfolio/activities"
    st, body = A._fetch(A.POLY_HOST + path + "?limit=200", A.poly_headers(kid.strip(), sec, path))
    return body if st == 200 and isinstance(body, dict) else None


READS = (("prophetx", read_prophetx, fills_prophetx), ("novig", read_novig, fills_novig), ("kalshi", read_kalshi, fills_kalshi),
         ("polymarket_us", read_polymarket, fills_polymarket))


def dry(data_dir, log=print, days=3):
    """the dry run: his fills of the last `days` days against the board now and the bets logged by hand (fixes/new.json)"""
    def load(name, key):
        try:
            d = json.load(open(os.path.join(data_dir, "latest", name)))
            return d if isinstance(d, list) else d.get(key) or []
        except Exception:
            return []
    idx = index(load("board.json", "games"), load("props.json", "docs"))
    try:
        hand = [e["doc"] for e in json.load(open(os.path.join(data_dir, "fixes", "new.json"))) if e.get("op") == "bet" and e["doc"].get("venue") in VENUES]
    except Exception:
        hand = []
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    fills, read = [], {}
    for v, rd, parse in READS:
        try:
            body = rd()
            read[v] = body is not None
            fills += [f for f in parse(body) if (f.get("at") or "") >= since] if body is not None else []
        except Exception as e:
            read[v] = False
            log(f"acct bets: {v} not read ({type(e).__name__})")
    rep = report(sorted(fills, key=lambda f: f.get("at") or ""), idx, [b for b in hand if (b.get("createdAt") or "") >= since])
    rep.update({"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "days": days, "read": read, "indexed": len(idx),
                "handNotSeen": [b["id"] for b in hand if (b.get("createdAt") or "") >= since and b["id"] not in {r.get("hand") for r in rep["rows"]}]})
    os.makedirs(os.path.join(data_dir, "latest", "exch"), exist_ok=True)
    json.dump(rep, open(os.path.join(data_dir, "latest", "exch", "acctbets_dry.json"), "w"), indent=1)
    log("acct bets (dry run, nothing written): " + ", ".join(
        f"{v} " + ("not read" if not read.get(v) else " ".join(f"{n} {w}" for w, n in sorted((rep["counts"].get(v) or {}).items())) or "0 fills") for v, _, _ in READS)
        + f"; {len(rep['handNotSeen'])} hand-logged exchange bet(s) with no fill found; {len(idx)} ids on the board")
    return rep
