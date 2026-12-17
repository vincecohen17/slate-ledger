"""Shadow maker orders against the exchanges' real order books (Dec 16-17). PLACES NOTHING.

The paper maker record (makers.py) guesses fills from the odds feed. This is the honest version: every decision is made
against the venue's own book, and a shadow order fills only on evidence from the venue itself. Each pre-game run, a venue:

  candidates  sides the feed links to the venue's own market (Kalshi ticker, Novig outcome id, ProphetX strike id) on a
              two-way line with a market-priced sharp fair, 15 min to 48 h from the start, fair 25-75%.
  post        our bid = the best resting bid on that side + one tick (a new best level), under the ask, kept only at 5%+
              over the fair after the venue's maker fee. Nothing is sent: the order lives in track/shadow/open.json.
  fill        Kalshi and Novig: their public trade tape. A taker who traded through our price after we posted would have
              hit our order first (ours is the best bid). Each trade counts once. ProphetX has no public tape: a fill is
              inferred when the level behind ours shrank AND the market's matched total rose (fillSrc "inferred").
  re-quote    someone now bids at or above us: one tick ahead of them if it still clears 5%, else stand down.
  cancel      the fair moved and our edge is under 0.5%, or the game is about to start.

Venue notes. Kalshi: public REST, no key, 1c ticks, maker fee as makers.MAKER_FEE_K. Novig: key in NOVIG_KEY_ID /
NOVIG_PRIVATE_KEY (signed GETs only); the book holds bids only, the ask on a side = 1 - the other side's bid; tape rows are
the taker's outcome and price, so a taker buying the OTHER side at 1 - our bid or more fills us; qty is taken as cents of
payout (unconfirmed: state keeps a sample against the feed's dollars on offer); makers pay nothing. ProphetX: key in
PROPHETX_ACCESS_KEY / PROPHETX_SECRET_KEY (reads only), one request a second so 30 events a run; a 0.5% fee on stake is
assumed (its docs show a fee on maker fills but not the rate).

A check every run (about 5 minutes when the board is live) is what a bot on this engine could do, so stale orders sit
exposed that long here too. Events go to track/shadow/log.jsonl; fills are graded from the final with closing-market CLV
into track/methods/graded.jsonl (m "shadow", venue): Methods keys shadow_kalshi / shadow_novig / shadow_prophetx.
"""
import json
import os
import time
from datetime import datetime, timedelta

import kalshi
import makers as MK
import novig
import prophetx

MIN_EDGE, CANCEL_EDGE = 0.05, 0.005
SIZE = 50.0                 # dollars a shadow order risks
AHEAD_H, MIN_AHEAD_MIN = 48, 15
MAX_OPEN = 150              # resting orders a venue
MAX_SPREAD, MAX_ASK_GAP, MAX_EDGE = 0.25, 0.15, 0.60     # as makers.py: past these the book is stale or the numbers don't match
HARD_S = 40                 # seconds a venue may spend checking its open orders
BUDGET_S = 20               # seconds a venue may spend on bulk reads, and again on new candidates (the board waits on this)


def _iso(t):
    return datetime.fromisoformat(str(t).replace("Z", "+00:00"))


def _p(data_dir, *a):
    return os.path.join(data_dir, "track", "shadow", *a)


def _load(fn, default):
    try:
        return json.load(open(fn))
    except Exception:
        return default


def _tail(link):
    return (link or "").split("?")[0].rstrip("/").split("/")[-1]


class Kalshi:
    name, tick, max_new, fill_src = "kalshi", 0.01, 60, "tape"

    def __init__(self):
        self.calls = 0

    def ready(self):
        return True

    def ids(self, pe, pe_opp, doc):
        kt = pe.get("kt")
        if not kt:
            return None
        ticker, side = kt.rsplit(":", 1)
        return {"key": kt, "ticker": ticker, "yn": side}

    def prepare(self, cands, orders):
        pass

    def cost(self, bid):
        return MK._cost("kalshi", bid)

    def quote(self, c):
        bk = kalshi.book(c["ticker"])
        self.calls += 1
        if not bk:
            return None
        mine, other = bk[c["yn"]], bk["no" if c["yn"] == "yes" else "yes"]
        best = mine[-1] if mine else (0.0, 0.0)
        return best[0], (1 - other[-1][0] if other else 1.0), best[1]

    def fills(self, o, since):
        tape = kalshi.trades(o["ticker"], since - 2)
        self.calls += 1
        n = 0.0
        for t in tape:
            if t["t"] <= since:
                continue
            px = t["yes"] if o["yn"] == "yes" else 1 - t["yes"]              # the price paid for OUR side in that trade
            if t["taker"] == ("no" if o["yn"] == "yes" else "yes") and px <= o["bid"] + 1e-9:
                n += t["n"]
        return n, max([since] + [t["t"] for t in tape])


class Novig:
    name, tick, max_new, fill_src = "novig", 0.005, 10 ** 6, "tape"
    MAX_EVENTS, QTY = 90, 0.01          # events read a run; qty units -> $1 contracts (assumed cents of payout)

    def __init__(self):
        self.calls, self.top, self.mid, self.seen, self.sample, self.vol = 0, {}, {}, set(), None, {}

    def ready(self):
        return novig.have_key()

    def ids(self, pe, pe_opp, doc):
        nid, opp, eid = pe.get("nid"), pe_opp.get("nid"), _tail((doc.get("links") or {}).get("novig"))
        if not (nid and opp and len(eid) > 20):
            return None
        if self.sample is None and pe_opp.get("avail"):
            self.sample = {"oid": nid, "feedAvailOpp": pe_opp["avail"], "feedOppPrice": pe_opp.get("p") or pe_opp.get("am")}
        return {"key": "novig:" + nid, "oid": nid, "opp": opp, "eid": eid}

    def prepare(self, cands, orders):
        eids = []
        for x in list(orders) + sorted(cands.values(), key=lambda c: c["commence"]):
            if x.get("eid") and x["eid"] not in eids:
                eids.append(x["eid"])
        t0 = time.time()
        for eid in eids[:self.MAX_EVENTS]:
            if time.time() - t0 > BUDGET_S:
                break
            d = novig.get("/v3/catalog/markets", {"event": eid, "limit": 2000})
            self.calls += 1
            time.sleep(0.08)
            for m in (d.get("items") or []) if isinstance(d, dict) else []:
                for o in m.get("outcomes") or []:
                    oid = o.get("outcomeId")
                    self.seen.add(oid)
                    self.mid[oid] = m.get("marketId")
                    self.vol[oid] = m.get("volume")
                    b = o.get("bid") or {}
                    try:
                        self.top[oid] = (float(b["price"]), float(b.get("qty") or 0) * self.QTY)
                    except Exception:
                        pass
        if self.sample and self.sample["oid"] in self.top:       # units check: our bid qty on a side vs the feed's dollars on offer
            self.sample["bookBid"] = self.top[self.sample["oid"]]

    def cost(self, bid):
        return bid                      # makers pay nothing pre-game (the market's own fee.preGame.makerCredit is 0)

    def quote(self, c):
        if c["oid"] not in self.seen:
            return None
        own, opp = self.top.get(c["oid"]), self.top.get(c["opp"])
        return (own[0] if own else 0.0), (1 - opp[0] if opp else 1.0), (own[1] if own else 0.0)

    def posted(self, o):
        o["vol"] = self.vol.get(o["oid"])

    def fills(self, o, since):
        mid = self.mid.get(o["oid"]) or o.get("mid")
        if not mid:
            return 0.0, since
        o["mid"] = mid
        vol = self.vol.get(o["oid"])
        if vol is not None and vol == o.get("vol"):       # the market's volume hasn't moved: nothing traded, no tape read
            return 0.0, since
        o["vol"] = vol
        d = novig.get(f"/v3/catalog/markets/{mid}/trades", {"limit": 500})
        self.calls += 1
        time.sleep(0.12)
        n, last = 0.0, since
        for t in (d.get("items") or []) if isinstance(d, dict) else []:
            try:
                ts, px, q = float(t["ts"]) / 1000, float(t["price"]), float(t["qty"]) * self.QTY
            except Exception:
                continue
            last = max(last, ts)
            # a row is the taker's outcome and price: a taker who paid 1 - our bid or more for the other side crossed our level
            if ts > since and t.get("outcomeId") == o["opp"] and px >= 1 - o["bid"] - 1e-9:
                n += q
        return n, last


class ProphetX:
    name, tick, max_new, fill_src = "prophetx", 0.005, 10 ** 6, "inferred"
    MAX_EVENTS, FEE = 30, 0.005

    def __init__(self):
        self.calls, self.lad, self.seen_ev = 0, {}, set()

    def ready(self):
        return bool(prophetx.mode())

    def ids(self, pe, pe_opp, doc):
        lid, opp, eid = pe.get("lid"), pe_opp.get("lid"), _tail((doc.get("links") or {}).get("prophetx")).split("-")[-1]
        if not (lid and opp and eid.isdigit()):
            return None
        return {"key": "prophetx:" + lid, "sid": lid, "opp": opp, "eid": int(eid)}

    def prepare(self, cands, orders):
        eids = []
        for x in list(orders) + sorted(cands.values(), key=lambda c: c["commence"]):
            if x.get("eid") and x["eid"] not in eids:
                eids.append(x["eid"])
        t0 = time.time()
        for eid in eids[:self.MAX_EVENTS]:
            if time.time() - t0 > BUDGET_S:
                break
            mk = prophetx.markets(eid)
            self.calls += 1
            if mk is None:
                continue
            self.seen_ev.add(eid)
            self.lad.update(prophetx.ladders(mk))

    def cost(self, bid):
        return bid * (1 + self.FEE)

    def _behind(self, c):
        """(the best maker bid on our side, $1 contracts resting there, the market's matched total) from the other side's ladder"""
        opp = self.lad.get(c["opp"])
        if not opp or not opp["lv"]:
            return 0.0, 0.0, (opp or self.lad.get(c["sid"]) or {}).get("tfq")
        return round(1 - opp["lv"][0][0], 4), opp["lv"][0][1], opp.get("tfq")

    def quote(self, c):
        if c["eid"] not in self.seen_ev:
            return None
        own = self.lad.get(c["sid"])
        best, size, _ = self._behind(c)
        return best, (own["lv"][0][0] if own and own["lv"] else 1.0), size

    def posted(self, o):
        best, size, tfq = self._behind(o)
        o["px"] = {"p": best, "n": size, "tfq": tfq}

    def fills(self, o, since):
        if o["eid"] not in self.seen_ev or "px" not in o:
            return 0.0, since
        was = o["px"]
        opp = self.lad.get(o["opp"]) or {"lv": []}
        now_n = sum(n for p, n in opp["lv"] if abs((1 - p) - was["p"]) < 1e-4)      # what still rests at the level we stepped ahead of
        _, _, tfq = self._behind(o)
        got = 0.0
        try:
            traded = tfq is not None and was.get("tfq") is not None and float(tfq) > float(was["tfq"]) + 1e-9
        except Exception:
            traded = False
        if traded and now_n < was["n"] - 1e-6:          # that level was eaten while the market matched money: ours went first
            got = was["n"] - now_n
        self.posted(o)
        return got, since


ADAPTERS = (Kalshi, Novig, ProphetX)


def candidates(game_docs, prop_docs, now, ad):
    out = {}
    for d, r, loc in MK._markets(game_docs, prop_docs):
        if not d.get("commence") or len(r.get("outcomes") or []) != 2:
            continue
        mins = (_iso(d["commence"]) - now).total_seconds() / 60
        if not MIN_AHEAD_MIN < mins <= AHEAD_H * 60:
            continue
        q = next((q for q in r.get("quotes") or [] if q.get("book") == ad.name and not q.get("stale")), None)
        if not q:
            continue
        kind = MK._kind(loc["market"], loc.get("player"))
        for i, o in enumerate(r["outcomes"]):
            pr = q.get("prices") or {}
            ids = ad.ids(pr.get(o) or {}, pr.get(r["outcomes"][1 - i]) or {}, d)
            f = r["fair"].get(o)
            if not ids or f is None or not 0.25 <= f <= 0.75:
                continue
            pt = MK._side_point(d, r, o, loc)
            out[ids["key"]] = {**ids, "venue": ad.name, "gameId": d["id"], "sport": d.get("sport"), "league": d.get("league"),
                               "matchup": f"{d.get('away')} @ {d.get('home')}", "commence": d["commence"], "market": loc["market"], "kind": kind,
                               "side": o, "point": pt, "player": loc.get("player"),
                               "team": (loc.get("team") or (o if "totals" not in loc["market"] and kind != "prop" else None)),
                               "label": MK._label(loc, o, pt), "fair": round(f, 4), "fw": r.get("fairWeight")}
    return out


def _venue(ad, op, vs, game_docs, prop_docs, now, ev):
    """one venue's pass over its open orders and new candidates; returns its board summary"""
    ts = now.timestamp()
    cands = candidates(game_docs, prop_docs, now, ad)
    mine = {k: o for k, o in op.items() if o.get("venue", "kalshi") == ad.name}
    ad.prepare(cands, [o for o in mine.values() if o.get("status") == "resting"])

    def logev(kind, o, **kw):
        ev.append({"at": now.isoformat(), "ev": kind, "venue": ad.name, "key": o["key"], "gameId": o["gameId"], "label": o["label"],
                   "bid": o.get("bid"), "fair": o.get("fairNow", o.get("fair")), **kw})

    t0, skipped = time.time(), 0
    for k, o in sorted(mine.items(), key=lambda kv: kv[1].get("checkedTs", 0)):       # the longest-unchecked first
        if o.get("status") != "resting":
            continue
        if time.time() - t0 > HARD_S:           # the board waits on this pass: the rest are checked next run
            skipped += 1
            continue
        if "tapeTs" not in o and o.get("fills"):      # orders from before Dec 17: the same trade was counted every run
            seen, keep = set(), []
            for f in o["fills"]:
                if f["n"] not in seen:
                    seen.add(f["n"])
                    keep.append(f)
            o["fills"], o["filled"] = keep, round(sum(f["n"] for f in keep), 2)
            o["tapeTs"] = o["checkedTs"]
        since = max(o["postedTs"], o.get("tapeTs", 0))
        got, o["tapeTs"] = ad.fills(o, since)
        got = min(o["size"] - o["filled"], got)
        c = cands.get(k)
        if c:
            o["fairNow"] = c["fair"]
        if got > 0:
            o["filled"] = round(o["filled"] + got, 2)
            o.setdefault("fills", []).append({"at": now.isoformat(), "n": round(got, 2), "fair": o.get("fairNow")})
            logev("fill", o, n=round(got, 2), of=o["size"], fairAtPost=o["fair"])
        o["checkedTs"] = ts
        if o["filled"] >= o["size"] - 1e-6:
            o["status"] = "filled"
            continue
        if now >= _iso(o["commence"]) - timedelta(minutes=2) or not c:
            o["status"] = "filled" if o["filled"] > 0 else "expired"
            logev("expire", o, filled=o["filled"])
            continue
        if c["fair"] / ad.cost(o["bid"]) - 1 < CANCEL_EDGE:
            o["status"] = "filled" if o["filled"] > 0 else "cancelled"
            logev("cancel", o, why="edge gone", filled=o["filled"])
            continue
        qt = ad.quote(o)
        if not qt:
            continue
        best, ask, _ = qt
        if ask - min(best, o["bid"]) > MAX_SPREAD + 0.02 or ask - c["fair"] > MAX_ASK_GAP + 0.02:
            o["status"] = "filled" if o["filled"] > 0 else "cancelled"
            logev("cancel", o, why="book too wide", filled=o["filled"])
            continue
        if best >= o["bid"] - 1e-9:         # someone bids at or above us: step ahead if it still pays, else stand down
            nb = round(best + ad.tick, 4)
            if nb < ask - 1e-9 and c["fair"] / ad.cost(nb) - 1 >= MIN_EDGE and nb <= 0.75:
                logev("requote", o, to=nb)
                o["bid"], o["postedTs"], o["tapeTs"], o["requotes"] = nb, ts, ts, o.get("requotes", 0) + 1
                if o["filled"] == 0:
                    o["cost"] = round(ad.cost(nb), 4)
                if hasattr(ad, "posted"):
                    ad.posted(o)
            else:
                o["status"] = "filled" if o["filled"] > 0 else "cancelled"
                logev("cancel", o, why="outbid past our price", filled=o["filled"])

    resting = sum(1 for o in mine.values() if o.get("status") == "resting")
    cooled = sorted((c for k, c in cands.items() if (k not in op or op[k].get("status") == "cancelled")
                     and ts - (op.get(k) or {}).get("checkedTs", 0) > 1800), key=lambda c: c["commence"])
    start_i = vs.get("cursor", 0) % max(1, len(cooled))
    looked, why, samples, gaps = 0, {}, [], []

    def no(reason):
        why[reason] = why.get(reason, 0) + 1

    t_new = time.time()
    for c in (cooled[start_i:] + cooled[:start_i])[:ad.max_new]:
        if resting >= MAX_OPEN or time.time() - t_new > BUDGET_S:
            break
        qt = ad.quote(c)
        looked += 1
        if not qt:
            no("no book read")
            continue
        best, ask, at_best = qt
        bid = round(best + ad.tick, 4)
        cost = ad.cost(bid)
        edge = c["fair"] / cost - 1
        if len(samples) < 6:
            samples.append({"label": c["label"], "fair": c["fair"], "best": best, "ask": round(ask, 4), "edge": round(edge, 4)})
        if best <= 0:
            no("no bid on our side")
        elif bid >= ask - 1e-9:
            no("no room under the ask")
        elif not 0.25 <= bid <= 0.75:
            no("bid outside 25-75c")
        elif ask - best > MAX_SPREAD or ask - c["fair"] > MAX_ASK_GAP or edge >= MAX_EDGE:
            no("book too wide or far from the fair")       # an empty or stale book: a lowball bid there only fills when we're wrong
        else:
            gaps.append(edge)
            if edge < MIN_EDGE:
                no("under 5% one tick ahead")
                continue
            o = {**c, "bid": bid, "cost": round(cost, 4), "ev": round(edge, 4), "size": round(SIZE / cost, 2), "filled": 0.0, "status": "resting",
                 "postedAt": now.isoformat(), "postedTs": ts, "checkedTs": ts, "tapeTs": ts, "ask": round(ask, 4), "bestBehind": round(best, 4),
                 "sizeBehind": at_best, "hrs": round((_iso(c["commence"]) - now).total_seconds() / 3600, 2)}
            if hasattr(ad, "posted"):
                ad.posted(o)
            op[c["key"]] = o
            mine[c["key"]] = o
            resting += 1
            logev("post", o, edge=o["ev"], ask=o["ask"])
    vs["cursor"] = (start_i + looked) % max(1, len(cooled)) if cooled and ad.max_new < 10 ** 5 else 0
    vs["why"], vs["samples"], vs["calls"], vs["skipped"], vs["secs"] = why, samples, ad.calls, skipped, round(time.time() - t0, 1)
    if ad.name == "novig":
        vs["api"] = dict(novig.STATE)
    wt = vs.setdefault("whyTot", {})
    for k_, v_ in why.items():
        wt[k_] = wt.get(k_, 0) + v_
    if gaps:
        gs = sorted(gaps)
        vs["edgeOneTickAhead"] = {"n": len(gs), "median": round(gs[len(gs) // 2], 4), "best": round(gs[-1], 4)}
    if getattr(ad, "sample", None):
        vs["unitsCheck"] = ad.sample
    tot = vs.setdefault("tot", {})
    for e in ev:
        if e["venue"] == ad.name and not e.get("_c"):
            tot[e["ev"]] = tot.get(e["ev"], 0) + 1
            e["_c"] = 1
    return {"candidates": len(cands), "resting": resting, "tot": tot, "why": wt, "edgeOneTickAhead": vs.get("edgeOneTickAhead"),
            "calls": ad.calls, "fillSrc": ad.fill_src, "secs": vs["secs"], "skipped": skipped}


def run(data_dir, game_docs, prop_docs, fin_by_gid, now, log=print):
    os.makedirs(_p(data_dir), exist_ok=True)
    op = _load(_p(data_dir, "open.json"), {})
    st = _load(_p(data_dir, "state.json"), {})
    if "v" not in st:           # the Kalshi-only state from Dec 16
        st = {"v": {"kalshi": {k: st[k] for k in ("cursor", "tot", "whyTot") if k in st}}}
    ev, ts, venues = [], now.timestamp(), {}
    for cls in ADAPTERS:
        ad = cls()
        if not ad.ready():
            continue
        try:
            venues[ad.name] = _venue(ad, op, st["v"].setdefault(ad.name, {}), game_docs, prop_docs, now, ev)
        except Exception as e:
            log(f"shadow {ad.name} failed: {type(e).__name__}: {str(e)[:120]}")
    if kalshi.SAMPLE:
        st["v"].setdefault("kalshi", {})["tape"] = dict(kalshi.SAMPLE)

    # grade finished orders that filled; drop the ones that never did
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
        venue = o.get("venue", "kalshi")
        ffair = next((f.get("fair") for f in o.get("fills") or [] if f.get("fair") is not None), None)
        rows.append({"d": o["commence"][:10], "m": "shadow", "gid": o["gameId"], "sport": o["sport"], "league": o.get("league"), "mk": o["market"],
                     "kind": o.get("kind"), "side": o["side"], "pt": o.get("point"), "player": o.get("player"), "venue": venue,
                     "fillSrc": "inferred" if venue == "prophetx" else "tape",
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
                e.pop("_c", None)
                f.write(json.dumps(e, separators=(",", ":")) + "\n")
    json.dump(op, open(_p(data_dir, "open.json"), "w"), separators=(",", ":"))
    st["lastAt"] = now.isoformat()
    json.dump(st, open(_p(data_dir, "state.json"), "w"))
    rest = [o for o in op.values() if o.get("status") == "resting"]
    tot = {}
    for v in venues.values():
        for k, n in (v.get("tot") or {}).items():
            tot[k] = tot.get(k, 0) + n
    board = {"updated": now.isoformat(), "venues": venues, "candidates": sum(v["candidates"] for v in venues.values()), "resting": len(rest),
             "waitingGrade": sum(1 for o in op.values() if o.get("status") != "resting" and o["filled"] > 0), "tot": tot, "graded": len(rows),
             "orders": sorted(({**{k: o.get(k) for k in ("label", "matchup", "league", "commence", "bid", "cost", "fair", "fairNow", "ev", "filled", "size",
                                                           "postedAt", "requotes", "ask", "kind")}, "venue": o.get("venue", "kalshi")}
                               for o in rest), key=lambda o: -(o.get("ev") or 0))[:60]}
    for name, v in venues.items():
        n = lambda k: sum(1 for e in ev if e["venue"] == name and e["ev"] == k)
        log(f"shadow {name}: {v['candidates']} sides linked, {v['calls']} reads in {v['secs']} s ({v['skipped']} left for next run), {v['resting']} resting, "
            + ", ".join(f"{n(k)} {k}" for k in ("post", "fill", "requote", "cancel", "expire")))
    if rows:
        log(f"shadow: {len(rows)} graded")
    return board
