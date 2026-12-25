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

VERIFY_MAX = 12           # candidates re-checked per run (sportsbook pairs first, then best first; 8 until Dec 23)
PM_MAX = 25               # Polymarket books read per run before any credit is spent (one gateway call every 2 s)
PM_FAIL_MIN = 30          # a pair that failed on Polymarket's own book keeps that verdict this long
NEED = 50                 # dollars a Polymarket leg must fill; it is priced where that much is on offer
VERIFY_DAY_MAX = 3000     # credits a Pacific day (latest/oppverify_state.json); a check is 1-2 credits
RECHECK_MIN = 8           # a key verified this recently keeps its stamp
MIN_ARB, MIN_MIDDLE = 0.01, 0.02      # only what could alert (alerts.py minArb / minMiddle defaults) is worth a credit
VERIFY_MIN_ARB = 0.003    # an arb still has to lock at least this much at the re-pulled prices
# reasons a fresh re-pull answers; the others (proxy venue, suspect, thin, bad check-in record, moving market) stay
BV_PAGES = 12             # Bovada game pages read per run (one a game, a second apart; no credits)
FRESH_WHY = ("seen on one pull so far", "our prices are ", "hasn't updated this price", "Polymarket US size not read")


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
    # pairs with no Polymarket leg first: they are the ones a feed re-pull can prove, and a Polymarket price is its top of book
    # until its book is read (free, before any credit: _poly_first)
    out.sort(key=lambda o: (any(l.get("book") == "polymarket_us" for l in o.get("legs") or []), -(o.get("score") or 0)))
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
        if l.get("pm"):
            d = polydepth.pm_depth(gw, l["pm"], NEED)
        else:
            slug = slug or polydepth.slug_from_payload(payload)
            d = polydepth.leg_depth(gw, slug, l, o.get("player"), NEED) if slug else None
        if d:
            q.update(cost=d["cost"], am=d["am"], avail=d["avail"], avail1c=d["avail1c"], availSrc="book",
                     **({"walked": True, "top": d["top"]} if d.get("walked") else {}))
        elif q.get("avail") is None:
            q["sizeUnknown"] = True


def _walk_note(name, q):
    return f"{name} fills ${NEED} only at {q['am']:+d} (its top price holds ${q['top']['avail']:,.0f})"


def _poly_first(o, gw, now):
    """an arb with a Polymarket leg, before any feed credit: read that leg's book and price it where NEED dollars fill, the
    other leg at the board's price. A failed verdict (the pair no longer locks there, or the whole book is too thin) is
    returned and the feed is never asked; None = it still locks (or the book can't be read): go on to the full re-check."""
    import polydepth
    S, legs, note, thin = 0.0, [], [], None
    for l in o["legs"]:
        if l.get("book") == "polymarket_us" and l.get("pm"):
            d = polydepth.pm_depth(gw, l["pm"], NEED)
            if not d:
                return None
            S += d["cost"]
            legs.append({"book": l["book"], "cost": d["cost"], "am": d["am"], "avail": d["avail"], "availSrc": "book",
                         **({"walked": True, "top": d["top"]} if d.get("walked") else {})})
            name = l.get("name") or "Polymarket US"
            if d["avail"] < NEED:
                thin = f"{name} only has ${d['avail']:,.0f} within reach of this price"
            elif d.get("walked"):
                note.append(_walk_note(name, legs[-1]))
        else:
            S += 1 / l["dec"]
            legs.append({"book": l["book"], "cost": round(1 / l["dec"], 4), "am": l.get("am")})
    p = 1 / S - 1
    if not thin and p >= VERIFY_MIN_ARB:
        return None
    why = thin or ((", ".join(note) or "prices moved") + f": {p * 100:+.1f}% there")
    return {"profit": round(p, 4), "at": now.isoformat(), "ok": False, "why": why, "legs": legs, "src": "book"}


def _own_quote(l, outs):
    """(quote, why) for a Bovada leg at the price on Bovada's own page, found by its outcome id. No quote = the page no
    longer shows this bet: the id is gone, or it sits at another number (the line moved)"""
    name = l.get("name") or "Bovada"
    x = (outs or {}).get(str(l.get("bsid")))
    if not x or not x.get("dec") or x["dec"] <= 1:
        return None, f"{name} no longer lists it (read from its own page)"
    if x.get("pt") is not None and l.get("point") is not None and abs(abs(x["pt"]) - abs(l["point"])) > 0.01:
        return None, f"{name} moved its line to {abs(x['pt']):g} (read from its own page)"
    cost = M.all_in_prob(M.implied_from_decimal(x["dec"]), (C.BOOKS.get(l["book"]) or {}).get("fee"))
    where = {k: v for k, v in (("bvg", x.get("grp")), ("bvm", x.get("mkt")), ("bvo", x.get("desc"))) if v}
    return {"book": l["book"], "cost": round(cost, 4), "am": M.american_from_prob(cost), "avail": None, "bookAge": 0, "own": True, **where}, ""


def where_line(l):
    """where a leg's price sits in the sportsbook's own menu, as its page names it (Dec 25): "On Bovada: Passing Props >
    Alternate Passing Touchdowns - Josh Allen (BUF) > To Record 2+ Passing Touchdowns". "" when the page did not say"""
    parts = [l.get(k) for k in ("bvg", "bvm", "bvo") if l.get(k)]
    return f"On {l.get('name') or 'Bovada'}: " + " > ".join(parts) if l.get("bvm") else ""


def _bovada_first(o, read, cache, now, tally):
    """a pair with a Bovada leg, before any feed credit (Dec 25): the feed's copy of a Bovada price can be minutes behind
    Bovada while its time says just read, so the leg is priced from Bovada's own game page (bovada.read, by the outcome id
    the leg carries). Returns (own, verdict): own = {leg index: quote from the page}; verdict = a failed check when the pair
    no longer pays with Bovada at its real price (no credit, no re-check slot), else None (go on: the other legs still get
    their re-check, with Bovada's price taken from `own`). A page that can't be read gives ({}, None): the feed as before"""
    import bovada
    own = {}
    for i, l in enumerate(o["legs"]):
        if l.get("book") != "bovada" or not l.get("bsid") or not l.get("vl"):
            continue
        path = bovada.path_of(l["vl"])
        if not path or (path not in cache and len(cache) >= BV_PAGES):
            continue
        outs = read(l["vl"], cache)
        if path not in cache:
            cache[path] = outs
        if outs is None:
            tally["unread"] = tally.get("unread", 0) + 1
            continue
        q, why = _own_quote(l, outs)
        tally["boardN"] = tally.get("boardN", 0) + 1
        if q is None or abs(q["cost"] - 1 / l["dec"]) > 0.005:
            tally["boardOff"] = tally.get("boardOff", 0) + 1
        if q is None:
            return {}, {"at": now.isoformat(), "ok": False, "why": why, "legs": [], "src": "page"}
        own[i] = q
    if not own:
        return {}, None
    quotes = [own.get(i) or {"book": l["book"], "cost": round(1 / l["dec"], 4), "am": l.get("am"), "avail": l.get("avail")}
              for i, l in enumerate(o["legs"])]
    ok, nums, why = judge(o, quotes)
    if ok:
        return own, None
    return own, dict(nums, at=now.isoformat(), ok=False, why=why + " (Bovada read from its own page)", legs=quotes, src="page")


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


OLD_MIN = 5     # a sportsbook price the feed has not re-read for longer than this is called old in the alert


def age_tag(name, age):
    """for an alert's title: "Bovada 1m", "Bovada 27m old" (age = minutes since the feed last read that book's price)"""
    if age is None:
        return ""
    return f"{name} <1m" if age < 1 else f"{name} {age:.0f}m" + (" old" if age > OLD_MIN else "")


def age_line(name, age):
    """for an alert's text. Dec 23: the feed re-reads Bovada's props every few minutes at best (42% of its prop quotes were
    5+ minutes old at our pulls that day, a quarter 25+), and a re-check that got such a quote said it was re-checked just now"""
    if age is None:
        return ""
    if age > OLD_MIN:
        return f"{name}'s price is {age:.0f} min old in the feed: open {name} and check it before you place the other leg."
    return f"{name}'s price was read {'under 1' if age < 1 else f'{age:.0f}'} min ago."


def age_notes(legs):
    """the lines for an arb's sportsbook legs: read from the book's own page (Dec 25), or a re-pulled feed price that is old
    (exchange legs are read from their own books)"""
    out = []
    for l in legs or []:
        if (C.BOOKS.get(l.get("book")) or {}).get("kind") != "book":
            continue
        name = l.get("name") or l["book"]
        if l.get("own"):
            out.append(f"{name} read from its own page." + (f" {where_line(l)}." if where_line(l) else ""))
        elif l.get("bookAge") is not None and l["bookAge"] > OLD_MIN:
            out.append(age_line(name, l["bookAge"]))
    return out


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
            moved = [_walk_note(n, q) if q.get("walked") else f"{n} now {q['am']:+d}"
                     for n, q, l in zip(names, quotes, o["legs"]) if abs(q["cost"] - 1 / l["dec"]) > 0.002]
            return False, {"profit": round(p, 4)}, "prices moved: " + (", ".join(moved) or "the pair no longer locks")
        return True, {"profit": round(p, 4)}, ""
    ev = (1 - S) + (o.get("pMiddle") or 0)
    if o.get("free") and 1 - S < 0:
        return False, {"ev": round(ev, 4), "worst": round(1 - S, 4)}, "no longer no-risk at the new prices"
    if ev < 0.005:
        return False, {"ev": round(ev, 4), "worst": round(1 - S, 4)}, "the middle's edge is gone at the new prices"
    return True, {"ev": round(ev, 4), "worst": round(1 - S, 4)}, ""


def run(opps, sport_of, data_dir, now, key=None, log=print, api=None, gw=None, page=None, own=True):
    """Re-check the best candidates; stamps o['verified'] and fixes o['why'] / o['confirmed'] in place. Returns n checked.
    page: reads a Bovada game page (bovada.read; tests pass their own); own False (cfg bovadaDirect false) never asks it"""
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
    n = npm = nbook = npage = 0
    pages, bv = {}, st.setdefault("bv", {})          # one page a game a run; bv: the day's page-against-feed tally
    if own and page is None:
        import bovada
        page = bovada.read
    import polydepth
    gw = gw or polydepth.Gateway(max_calls=PM_MAX + VERIFY_MAX * 2 + 4, log=log)
    for o in candidates(opps):
        k = o.get("key") or ""
        prev = seen.get(k)
        keep = PM_FAIL_MIN if prev and prev.get("src") == "book" and not prev.get("ok") else RECHECK_MIN
        if prev and (now - datetime.fromisoformat(prev["at"])).total_seconds() < keep * 60:
            _apply(o, prev)
            continue
        mine = {}
        if own and page:
            try:
                mine, ver = _bovada_first(o, page, pages, now, bv)
            except Exception as e:
                mine, ver = {}, None
                bv["err"] = bv.get("err", 0) + 1
            if ver:                 # settled on Bovada's own page: no credit, no re-check slot
                npage += 1
                seen[k] = ver
                _apply(o, ver)
                continue
        if o["kind"] == "arb" and any(l.get("book") == "polymarket_us" and l.get("pm") for l in o["legs"]):
            if npm >= PM_MAX:
                o.setdefault("why", []).append("not re-checked yet (more on the board than one run checks)")
                o["confirmed"] = False
                continue
            npm += 1
            ver = _poly_first(o, gw, now)
            if ver:                 # settled on Polymarket's own book: no credit, no re-check slot
                nbook += 1
                seen[k] = ver
                _apply(o, ver)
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
        for i, q in mine.items():       # Bovada at its own page's price; the feed's fresh copy is only counted against it
            fq = quotes[i]
            bv["feedN"] = bv.get("feedN", 0) + 1
            if fq is None or abs(fq["cost"] - q["cost"]) > 0.005:
                bv["feedOff"] = bv.get("feedOff", 0) + 1
                if fq is not None and fq.get("bookAge") is not None and fq["bookAge"] < 2:
                    bv["feedOffFresh"] = bv.get("feedOffFresh", 0) + 1         # off while the feed's own time said under 2 min
            quotes[i] = q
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
    if n or nbook or npage:
        log(f"opp verify: {n} re-checked live, {sum(1 for o in opps if (o.get('verified') or {}).get('ok'))} still there; "
            f"{nbook} of {npm} Polymarket pairs dropped on its own book (no money where they locked); {st['credits']} credits today")
    if pages or bv.get("unread"):
        log(f"opp verify: Bovada {sum(1 for v in pages.values() if v is not None)} of {len(pages)} page(s) read, {npage} pair(s) dropped "
            f"at its own price; today its page differed from the board on {bv.get('boardOff', 0)} of {bv.get('boardN', 0)} legs and "
            f"from the feed's re-pull on {bv.get('feedOff', 0)} of {bv.get('feedN', 0)} ({bv.get('feedOffFresh', 0)} with a feed time under 2 min)")
    return n


def _apply(o, ver):
    o["verified"] = ver
    why = [w for w in o.get("why") or [] if not (ver.get("ok") and w.startswith(FRESH_WHY))]
    if ver.get("ok"):
        # the prices just read win over the board's: legs, stakes and the headline number follow them
        for l, q in zip(o["legs"], ver.get("legs") or []):
            if q:
                l.update(am=q["am"], dec=round(1 / q["cost"], 4), avail=q.get("avail"), bookAge=q.get("bookAge"), age=0)
                if q.get("own"):
                    l["own"] = True             # read from the sportsbook's own page, not the feed's copy
                    l.update({k: q[k] for k in ("bvg", "bvm", "bvo") if q.get(k)})          # and where it sits there
                else:
                    l.pop("own", None)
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
