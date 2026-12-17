"""Shadow maker orders on Kalshi against its real order book and trade tape (Dec 16). PLACES NOTHING.

The paper maker record (makers.py) guesses fills from the feed: "the level behind ours was eaten or vanished". This is the
honest version for one venue. Each pre-game run:

  candidates  every Kalshi market the feed links (its own ticker and side, from the feed's bet link) on a two-way line
              with a market-priced sharp fair, 15 min to 48 h from the start, fair 25-75%.
  post        read the real book. Our bid = the best resting bid on that side + 1c (a new best level), never at or
              through the ask (1 - the best bid on the other side). Kept only at 5%+ over the fair after the maker fee.
              Nothing is sent: the order lives in track/shadow/open.json with the time it would have gone in.
  fill        the public tape since then. A taker who sold into the bids at our price or lower would have hit our order
              first (ours is the best bid), so those trades fill it, up to its size. Trades that only happened because
              the price ran through us count too: that is how a resting order gets picked off, and the point of the test.
  re-quote    someone now bids at or above us: move one tick ahead of them if it still clears 5%, else stand down.
  cancel      the fair moved and the edge at our price is under 0.5%, or the game is about to start.

A check every run (about 5 minutes when the board is live) is what a bot on this engine could do, so stale orders sit
exposed for that long here too. Every event goes to track/shadow/log.jsonl; fills are graded from the final with their
closing-market CLV into track/methods/graded.jsonl (m "shadow", venue kalshi): Methods board key shadow_kalshi.
Summary in rep.shadow (Edges > Make orders). The four numbers that decide whether a real bot is worth running: fill rate,
the fair's move from post to fill (picked off or not), CLV at the close, and results.
"""
import json
import os
from datetime import datetime, timedelta

import kalshi
import makers as MK

VENUE = "kalshi"
TICK = 0.01
MIN_EDGE, CANCEL_EDGE = 0.05, 0.005
SIZE = 50.0                 # dollars a shadow order risks
AHEAD_H, MIN_AHEAD_MIN = 48, 15
MAX_NEW_BOOKS = 60          # order books read for new candidates a run (open orders are always read)
MAX_OPEN = 150


def _iso(t):
    return datetime.fromisoformat(str(t).replace("Z", "+00:00"))


def _p(data_dir, *a):
    return os.path.join(data_dir, "track", "shadow", *a)


def _load(fn, default):
    try:
        return json.load(open(fn))
    except Exception:
        return default


def candidates(game_docs, prop_docs, now):
    out = {}
    for d, r, loc in MK._markets(game_docs, prop_docs):
        if not d.get("commence"):
            continue
        mins = (_iso(d["commence"]) - now).total_seconds() / 60
        if not MIN_AHEAD_MIN < mins <= AHEAD_H * 60:
            continue
        q = next((q for q in r.get("quotes") or [] if q.get("book") == VENUE and not q.get("stale")), None)
        if not q:
            continue
        kind = MK._kind(loc["market"], loc.get("player"))
        for o in r["outcomes"]:
            kt = ((q.get("prices") or {}).get(o) or {}).get("kt")
            f = r["fair"].get(o)
            if not kt or f is None or not 0.25 <= f <= 0.75:
                continue
            ticker, side = kt.rsplit(":", 1)
            pt = MK._side_point(d, r, o, loc)
            out[kt] = {"key": kt, "ticker": ticker, "yn": side, "gameId": d["id"], "sport": d.get("sport"), "league": d.get("league"),
                       "matchup": f"{d.get('away')} @ {d.get('home')}", "commence": d["commence"], "market": loc["market"], "kind": kind,
                       "side": o, "point": pt, "player": loc.get("player"),
                       "team": (loc.get("team") or (o if "totals" not in loc["market"] and kind != "prop" else None)),
                       "label": MK._label(loc, o, pt), "fair": round(f, 4), "fw": r.get("fairWeight")}
    return out


def _quote(bk, yn):
    """(best resting bid on our side, the ask we must stay under, contracts at that best bid) from a real book"""
    mine, other = bk[yn], bk["no" if yn == "yes" else "yes"]
    best = mine[-1] if mine else (0.0, 0.0)
    ask = 1 - other[-1][0] if other else 1.0
    return best[0], ask, best[1]


def _cost(bid):
    return MK._cost(VENUE, bid)


def _fills(o, tape):
    """contracts of ours the tape would have filled: takers selling our side at our price or lower, after we posted"""
    n, since = 0.0, max(o["postedTs"], o.get("tapeTs", 0))      # each trade counts once (Dec 17: min_ts alone re-read old trades)
    for t in tape:
        if t["t"] <= since:
            continue
        px = t["yes"] if o["yn"] == "yes" else 1 - t["yes"]             # the price paid for OUR side in that trade
        sold_ours = t["taker"] == ("no" if o["yn"] == "yes" else "yes")   # the taker bought the other side = sold ours
        if sold_ours and px <= o["bid"] + 1e-9:
            n += t["n"]
    return n


def run(data_dir, game_docs, prop_docs, fin_by_gid, now, log=print):
    os.makedirs(_p(data_dir), exist_ok=True)
    op = _load(_p(data_dir, "open.json"), {})
    st = _load(_p(data_dir, "state.json"), {"cursor": 0})
    cands = candidates(game_docs, prop_docs, now)
    ev, ts = [], now.timestamp()
    n_calls = 0

    def logev(kind, o, **kw):
        ev.append({"at": now.isoformat(), "ev": kind, "key": o["key"], "gameId": o["gameId"], "label": o["label"], "bid": o.get("bid"),
                   "fair": o.get("fairNow", o.get("fair")), **kw})

    # 1. open orders: fills from the tape, then cancel / re-quote against the real book
    for k, o in list(op.items()):
        if o.get("status") != "resting":
            continue
        start = _iso(o["commence"])
        if "tapeTs" not in o and o.get("fills"):      # orders from before the fix: the same trade was counted every run
            seen, keep = set(), []
            for f in o["fills"]:
                if f["n"] not in seen:
                    seen.add(f["n"])
                    keep.append(f)
            o["fills"], o["filled"] = keep, round(sum(f["n"] for f in keep), 2)
            o["tapeTs"] = o["checkedTs"]
        tape = kalshi.trades(o["ticker"], max(o["postedTs"], o.get("tapeTs", 0)) - 2)
        n_calls += 1
        got = min(o["size"] - o["filled"], _fills(o, tape))
        c = cands.get(k)
        if c:
            o["fairNow"] = c["fair"]
        if got > 0:
            o["filled"] = round(o["filled"] + got, 2)
            o.setdefault("fills", []).append({"at": now.isoformat(), "n": round(got, 2), "fair": o.get("fairNow")})
            logev("fill", o, n=round(got, 2), of=o["size"], fairAtPost=o["fair"])
        o["checkedTs"] = ts
        o["tapeTs"] = max([o.get("tapeTs", 0)] + [t["t"] for t in tape])
        if o["filled"] >= o["size"] - 1e-6:
            o["status"] = "filled"
            continue
        if now >= start - timedelta(minutes=2) or not c:
            o["status"] = "filled" if o["filled"] > 0 else "expired"
            logev("expire", o, filled=o["filled"])
            continue
        if c["fair"] / _cost(o["bid"]) - 1 < CANCEL_EDGE:
            o["status"] = "filled" if o["filled"] > 0 else "cancelled"
            logev("cancel", o, why="edge gone", filled=o["filled"])
            continue
        bk = kalshi.book(o["ticker"])
        n_calls += 1
        if not bk:
            continue
        best, ask, _ = _quote(bk, o["yn"])
        if best >= o["bid"] - 1e-9:         # someone bids at or above us: step ahead if it still pays, else stand down
            nb = round(best + TICK, 2)
            if nb < ask - 1e-9 and c["fair"] / _cost(nb) - 1 >= MIN_EDGE and nb <= 0.75:
                logev("requote", o, to=nb)
                o["bid"], o["postedTs"], o["requotes"] = nb, ts, o.get("requotes", 0) + 1
                if o["filled"] == 0:
                    o["cost"] = round(_cost(nb), 4)
            else:
                o["status"] = "filled" if o["filled"] > 0 else "cancelled"
                logev("cancel", o, why="outbid past our price", filled=o["filled"])

    # 2. new orders: candidates with no order yet, a rotating slice of them each run
    resting = sum(1 for o in op.values() if o.get("status") == "resting")
    fresh = sorted((c for k, c in cands.items() if k not in op or op[k].get("status") in ("cancelled",)), key=lambda c: c["commence"])
    cooled = [c for c in fresh if ts - (op.get(c["key"]) or {}).get("checkedTs", 0) > 1800]     # a cancelled one waits 30 min
    start_i = st.get("cursor", 0) % max(1, len(cooled))
    looked, why, samples, gaps = 0, {}, [], []
    for c in (cooled[start_i:] + cooled[:start_i])[:MAX_NEW_BOOKS]:
        if resting >= MAX_OPEN:
            break
        bk = kalshi.book(c["ticker"])
        n_calls += 1
        looked += 1
        if not bk:
            why["no book"] = why.get("no book", 0) + 1
            continue
        best, ask, at_best = _quote(bk, c["yn"])
        bid = round(best + TICK, 2)
        cost = _cost(bid)
        edge = c["fair"] / cost - 1
        if len(samples) < 6:
            samples.append({"t": c["ticker"], "yn": c["yn"], "label": c["label"], "fair": c["fair"], "best": best, "ask": round(ask, 4), "edge": round(edge, 4)})
        if best <= 0:
            why["no bid on our side"] = why.get("no bid on our side", 0) + 1
            continue
        if bid >= ask - 1e-9:
            why["no room under the ask"] = why.get("no room under the ask", 0) + 1
            continue
        if not 0.25 <= bid <= 0.75:
            why["bid outside 25-75c"] = why.get("bid outside 25-75c", 0) + 1
            continue
        gaps.append(edge)
        if edge < MIN_EDGE:
            why["under 5% one tick ahead"] = why.get("under 5% one tick ahead", 0) + 1
            continue
        o = {**c, "bid": bid, "cost": round(cost, 4), "ev": round(edge, 4), "size": round(SIZE / cost, 2), "filled": 0.0, "status": "resting",
             "postedAt": now.isoformat(), "postedTs": ts, "checkedTs": ts, "ask": round(ask, 4), "bestBehind": round(best, 4),
             "sizeBehind": at_best, "hrs": round((_iso(c["commence"]) - now).total_seconds() / 3600, 2)}
        op[c["key"]] = o
        resting += 1
        logev("post", o, edge=o["ev"], ask=o["ask"])
    st["cursor"] = (start_i + looked) % max(1, len(cooled)) if cooled else 0

    # 3. grade finished orders that filled; drop the ones that never did
    import closemkt
    import ledger
    rows = []
    for k, o in list(op.items()):
        if o.get("status") == "resting":
            continue
        if o["filled"] <= 0:
            if ts - o.get("checkedTs", ts) > 3 * 3600 or now > _iso(o["commence"]):
                op.pop(k)
            continue
        leg = {"gameId": o["gameId"], "market": o["market"], "side": o["side"], "point": o.get("point"), "team": o.get("team"), "player": o.get("player")}
        try:
            g = ledger.grade_leg(data_dir, leg, fin_by_gid)
        except Exception:
            g = None
        if g is None:
            if now - _iso(o["commence"]) > timedelta(days=4):
                op.pop(k)
            continue
        y = None if g.get("void") else g.get("y")
        try:
            cl = (closemkt.leg_close(data_dir, leg, o["sport"], o["commence"]) or {}).get("p")
        except Exception:
            cl = None
        ffair = next((f.get("fair") for f in o.get("fills") or [] if f.get("fair") is not None), None)
        rows.append({"d": o["commence"][:10], "m": "shadow", "gid": o["gameId"], "sport": o["sport"], "league": o.get("league"), "mk": o["market"],
                     "kind": o.get("kind"), "side": o["side"], "pt": o.get("point"), "player": o.get("player"), "venue": VENUE,
                     "dec": round(1 / o["cost"], 4), "fair": o["fair"], "fairFill": ffair, "close": cl,
                     "clv": round(cl / o["cost"] - 1, 4) if cl else None, "evAtPost": o.get("ev"), "frac": round(o["filled"] / o["size"], 3),
                     "requotes": o.get("requotes", 0), "y": y, "pnl": None if y is None else round(y / o["cost"] - 1, 4)})
        op.pop(k)
    if rows:
        gfn = os.path.join(data_dir, "track", "methods", "graded.jsonl")
        os.makedirs(os.path.dirname(gfn), exist_ok=True)
        with open(gfn, "a") as f:
            for r in rows:
                f.write(json.dumps(r, separators=(",", ":")) + "\n")
    if ev:
        with open(_p(data_dir, "log.jsonl"), "a") as f:
            for e in ev:
                f.write(json.dumps(e, separators=(",", ":")) + "\n")
    json.dump(op, open(_p(data_dir, "open.json"), "w"), separators=(",", ":"))
    tot = st.setdefault("tot", {})
    for e in ev:
        tot[e["ev"]] = tot.get(e["ev"], 0) + 1
    st["lastAt"], st["calls"] = now.isoformat(), n_calls
    st["why"], st["samples"] = why, samples
    wt = st.setdefault("whyTot", {})
    for k_, v_ in why.items():
        wt[k_] = wt.get(k_, 0) + v_
    if gaps:
        gs = sorted(gaps)
        st["edgeOneTickAhead"] = {"n": len(gs), "median": round(gs[len(gs) // 2], 4), "best": round(gs[-1], 4)}
    if kalshi.SAMPLE:
        st["tape"] = {**st.get("tape", {}), **kalshi.SAMPLE}      # one raw trade, trades seen / parsed this run
    json.dump(st, open(_p(data_dir, "state.json"), "w"))
    rest = [o for o in op.values() if o.get("status") == "resting"]
    board = {"updated": now.isoformat(), "venue": VENUE, "candidates": len(cands), "resting": len(rest),
             "waitingGrade": sum(1 for o in op.values() if o.get("status") != "resting" and o["filled"] > 0),
             "tot": tot, "graded": len(rows), "calls": n_calls, "why": st.get("whyTot"), "edgeOneTickAhead": st.get("edgeOneTickAhead"),
             "orders": sorted(({k: o.get(k) for k in ("label", "matchup", "league", "commence", "bid", "cost", "fair", "fairNow", "ev", "filled", "size", "postedAt", "requotes", "ask", "kind")}
                               for o in rest), key=lambda o: -(o.get("ev") or 0))[:40]}
    log(f"shadow: {len(cands)} Kalshi sides linked, {n_calls} book/tape reads, {len(rest)} resting, "
        + ", ".join(f"{sum(1 for e in ev if e['ev'] == k)} {k}" for k in ("post", "fill", "requote", "cancel", "expire")) + f"; {len(rows)} graded")
    return board
