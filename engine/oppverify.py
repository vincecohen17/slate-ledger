"""Live re-check of arbs and middles before anything is alerted (Nov 29, Vince: "anytime we have an arb on the board it
should be verified").

An arb on the board is built from the last pull, which can be minutes old, and most flagged ones were gone by the time
they were checked by hand. So each candidate gets its own targeted re-pull right away: one event call with just its
market(s) and just its legs' venues (1-2 credits), its legs re-priced all-in from that payload, and the pair re-tested:

    arb      still locks a profit at the new prices (1 / S - 1 >= VERIFY_MIN_ARB)
    middle   EV at the new prices with the same window chance still clears its bar (no-risk middles: still no loss)

Passing stamps o["verified"] = {at, ok: true, profit/ev now, legs: [{book, am, cost, avail, bookAge}]} and clears the
freshness reasons the re-pull settles (one pull so far, our prices N min old, a sportsbook price not updated): the
prices were read seconds ago. Failing stamps ok: false with what changed, and the opp stays unconfirmed. Alerts go out
only for ok ones. Runs in GitHub Actions with the API key, so it works with Vince's computer off; nothing logs in
anywhere and nothing is ever placed.
"""
import json
import os
from datetime import datetime, timezone

import config as C
import oddsmath as M

VERIFY_MAX = 8            # candidates re-checked per run (best first)
VERIFY_DAY_MAX = 3000     # credits a Pacific day (latest/oppverify_state.json); a check is 1-2 credits
RECHECK_MIN = 8           # a key verified this recently keeps its stamp
MIN_ARB, MIN_MIDDLE = 0.01, 0.02      # only what could alert (alerts.py minArb / minMiddle defaults) is worth a credit
VERIFY_MIN_ARB = 0.003    # an arb still has to lock at least this much at the re-pulled prices
# reasons a fresh re-pull answers; the others (proxy venue, suspect, thin, bad check-in record, moving market) stay
FRESH_WHY = ("seen on one pull so far", "our prices are ", "hasn't updated this price")


def _state(data_dir, day):
    fn = os.path.join(data_dir, "latest", "oppverify_state.json")
    try:
        st = json.load(open(fn))
    except Exception:
        st = {}
    if st.get("day") != day:
        st = {"day": day, "credits": 0, "seen": st.get("seen", {})}
    return fn, st


def candidates(opps):
    """Opps worth a credit: not too-good-to-be-true, not thin, no borrowed (proxy) leg, and whose only doubts are ones
    a fresh pull can settle (or none). Best first."""
    out = []
    for o in opps:
        if o.get("live") or o.get("suspect") or o.get("thin"):
            continue
        if (o["kind"] == "arb" and (o.get("profit") or 0) < MIN_ARB) or \
                (o["kind"] == "middle" and not o.get("free") and (o.get("ev") or 0) < MIN_MIDDLE):
            continue
        if any(l.get("proxy") for l in o.get("legs") or []):
            continue
        other = [w for w in o.get("why") or [] if not w.startswith(FRESH_WHY)]
        if any(not w.startswith("market on the move") for w in other):
            continue        # a venue with a poor check-in record: a re-pull can't fix that
        out.append(o)
    out.sort(key=lambda o: -(o.get("score") or 0))
    return out


def _markets(o):
    mk = set()
    for l in o["legs"]:
        m = l.get("market") or o.get("market") or ""
        if not m:
            continue
        mk.add(m)
        if m.startswith(("player_", "batter_", "pitcher_")) and not m.endswith("_alternate"):
            mk.add(m + "_alternate")       # props: the ladder number may only be in the alternate market
    return sorted(mk)


def _base(m):
    m = m[:-len("_alternate")] if m.endswith("_alternate") else m
    return m[len("alternate_"):] if m.startswith("alternate_") else m


def match_leg(payload, leg, player=None, now=None):
    """The re-pulled quote for one leg: {cost, am, avail, bookAge} or None when the venue no longer lists it."""
    want = _base(leg.get("market") or "")
    side, pt = leg.get("side"), leg.get("point")
    fee = (C.BOOKS.get(leg["book"]) or {}).get("fee")
    for bm in (payload or {}).get("bookmakers") or []:
        if bm.get("key") != leg["book"]:
            continue
        for m in bm.get("markets") or []:
            if _base(m.get("key") or "") != want:
                continue
            for o in m.get("outcomes") or []:
                name, desc = o.get("name"), o.get("description")
                if player and not desc and name not in ("Over", "Under", "Yes", "No"):
                    name, desc = "Yes", name
                if player and desc != player:
                    continue
                if name != side:
                    continue
                if pt is not None and (o.get("point") is None or abs(o["point"] - pt) > 1e-9):
                    continue
                if pt is None and o.get("point") is not None and not want.startswith("h2h") and player is None:
                    continue
                dec = o.get("price")
                if not dec or dec < C.MIN_DEC_PRICE:
                    return None
                cost = M.all_in_prob(M.implied_from_decimal(dec), fee)
                upd = m.get("last_update") or bm.get("last_update")
                age = None
                if upd and now:
                    try:
                        age = round((now - datetime.fromisoformat(upd.replace("Z", "+00:00"))).total_seconds() / 60, 1)
                    except Exception:
                        pass
                return {"book": leg["book"], "cost": round(cost, 4), "am": M.american_from_prob(cost),
                        "avail": o.get("bet_limit"), "bookAge": age}
    return None


def _poly_books(payload, o, quotes, gw, log=print):
    """Polymarket legs: the Odds API rarely says how much is on offer, so read the leg's own order book on the gateway
    (polydepth.py). The book's best price and the dollars at it replace the feed's quote; a book that can't be read
    marks the leg sizeUnknown (it can't alert)."""
    import polydepth
    slug = None
    for l, q in zip(o["legs"], quotes):
        if l.get("book") != "polymarket_us" or q is None:
            continue
        slug = slug or polydepth.slug_from_payload(payload)
        d = polydepth.leg_depth(gw, slug, l, o.get("player")) if slug else None
        if d:
            q.update(cost=d["cost"], am=d["am"], avail=d["avail"], avail1c=d["avail1c"], availSrc="book")
        elif q.get("avail") is None:
            q["sizeUnknown"] = True


def _size_ok(o, quotes):
    """(ok, why) on size: every exchange leg must say how much it fills, and the pair must take $50+ in all"""
    from opps import THIN
    names = [l.get("name") or l["book"] for l in o["legs"]]
    unk = [n for n, q in zip(names, quotes) if q and q.get("sizeUnknown")]
    if unk:
        return False, f"{', '.join(unk)}: couldn't read how much is on offer"
    caps = [(q["avail"] / q["cost"], n, q["avail"]) for n, q in zip(names, quotes) if q and q.get("avail") is not None and q["cost"]]
    if caps:
        mp, n, av = min(caps)
        S = sum(q["cost"] for q in quotes)
        if mp * S < 2 * THIN:
            return False, f"{n} only has ${av:,.0f} at this price"
    return True, ""


def judge(o, quotes):
    """(ok, numbers, reason) for the opp at the re-pulled leg prices"""
    names = [l.get("name") or l["book"] for l in o["legs"]]
    gone = [n for n, q in zip(names, quotes) if q is None]
    if gone:
        return False, {}, f"{', '.join(gone)} no longer lists it"
    S = sum(q["cost"] for q in quotes)
    if o["kind"] == "arb":
        p = 1 / S - 1
        if p < VERIFY_MIN_ARB:
            moved = [f"{n} now {q['am']:+d}" for n, q, l in zip(names, quotes, o["legs"]) if abs(q["cost"] - 1 / l["dec"]) > 0.002]
            return False, {"profit": round(p, 4)}, "prices moved: " + (", ".join(moved) or "the pair no longer locks")
        return True, {"profit": round(p, 4)}, ""
    ev = (1 - S) + (o.get("pMiddle") or 0)
    if o.get("free") and 1 - S < 0:
        return False, {"ev": round(ev, 4), "worst": round(1 - S, 4)}, "no longer no-risk at the new prices"
    if ev < 0.005:
        return False, {"ev": round(ev, 4), "worst": round(1 - S, 4)}, "the middle's edge is gone at the new prices"
    return True, {"ev": round(ev, 4), "worst": round(1 - S, 4)}, ""


def run(opps, sport_of, data_dir, now, key=None, log=print, api=None):
    """Re-check the best candidates; stamps o['verified'] and fixes o['why'] / o['confirmed'] in place. Returns n checked."""
    key = key or os.environ.get("ODDS_API_KEY")
    if not opps or not (key or api):
        return 0
    from zoneinfo import ZoneInfo
    day = now.astimezone(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")
    fn, st = _state(data_dir, day)
    seen = {k: v for k, v in (st.get("seen") or {}).items()
            if (now - datetime.fromisoformat(v["at"])).total_seconds() < 6 * 3600}
    if api is None:
        from api import OddsAPI
        api = OddsAPI(key, max_credits=max(0, VERIFY_DAY_MAX - st["credits"]))
    n = 0
    import polydepth
    gw = polydepth.Gateway(max_calls=VERIFY_MAX * 3 + 4, log=log)
    for o in candidates(opps):
        k = o.get("key") or ""
        prev = seen.get(k)
        if prev and (now - datetime.fromisoformat(prev["at"])).total_seconds() < RECHECK_MIN * 60:
            _apply(o, prev)
            continue
        if n >= VERIFY_MAX:
            o.setdefault("why", []).append("not re-checked yet (more on the board than one run checks)")
            o["confirmed"] = False
            continue
        sport = sport_of.get(o.get("gameId"))
        if not sport:
            continue
        before = api.used_run
        try:
            payload = api.event_odds(sport, o["gameId"], _markets(o), bookmakers=sorted({l["book"] for l in o["legs"]}))
        except Exception as e:
            o.setdefault("why", []).append(f"live re-check failed ({type(e).__name__}): check both apps")
            o["confirmed"] = False
            if type(e).__name__ == "BudgetExceeded":
                log("opp verify: day budget used; the rest stay unconfirmed")
                break
            continue
        st["credits"] += api.used_run - before
        n += 1
        quotes = [match_leg(payload, l, o.get("player"), now) for l in o["legs"]]
        _poly_books(payload, o, quotes, gw, log)
        ok, nums, why = judge(o, quotes)
        if ok:
            ok, why = _size_ok(o, quotes)
        ver = dict(nums, at=now.isoformat(), ok=ok, why=why, legs=quotes)
        seen[k] = ver
        _apply(o, ver)
    st["seen"] = seen
    try:
        json.dump(st, open(fn, "w"), separators=(",", ":"))
    except Exception:
        pass
    if n:
        log(f"opp verify: {n} re-checked live, {sum(1 for o in opps if (o.get('verified') or {}).get('ok'))} still there; "
            f"{st['credits']} credits today")
    return n


def _apply(o, ver):
    o["verified"] = ver
    why = [w for w in o.get("why") or [] if not (ver.get("ok") and w.startswith(FRESH_WHY))]
    if ver.get("ok"):
        # the prices just read win over the board's: legs, stakes and the headline number follow them
        for l, q in zip(o["legs"], ver.get("legs") or []):
            if q:
                l.update(am=q["am"], dec=round(1 / q["cost"], 4), avail=q.get("avail"), bookAge=q.get("bookAge"), age=0)
                if q.get("availSrc"):
                    l["availSrc"] = q["availSrc"]
        S = sum(1 / l["dec"] for l in o["legs"])
        o["stakes"] = [round((1 / l["dec"]) / S, 4) for l in o["legs"]]
        if o["kind"] == "arb":
            o["profit"] = ver.get("profit", o.get("profit"))
        else:
            o["ev"], o["worst"] = ver.get("ev", o.get("ev")), ver.get("worst", o.get("worst"))
        caps = [l["avail"] * l["dec"] for l in o["legs"] if l.get("avail") is not None]
        if caps:            # size from the prices just read (Polymarket from its own book)
            from opps import THIN
            mp = min(caps)
            o["maxPay"], o["maxStake"] = round(mp, 2), round(mp * S, 2)
            o["maxProfit"] = round(mp * (1 - S), 2) if o["kind"] == "arb" else round(mp * (o.get("ev") or 0), 2)
            o["thin"] = mp * S < 2 * THIN
    else:
        why.append("re-checked live: " + (ver.get("why") or "gone"))
    o["why"] = why
    o["confirmed"] = not why
