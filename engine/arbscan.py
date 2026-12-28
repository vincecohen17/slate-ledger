"""Minute arb scan (Dec 22, Vince: catch the arbs that only live about 15 minutes close to game time).

Three parts, each small:
  watch()       the full run: every pre-game two-way row where an exchange side (Kalshi / Novig / ProphetX / Polymarket US) plus the
                best OTHER venue on the opposite side is within NEAR of a dollar. Only those rows can turn into an arb on a small
                exchange move, so only those ride along in the fast-books source (fastbooks.source(watch=...)).
  candidates()  the fast loop (the always-on box every 20 s, else the watcher every minute): with the exchange side re-read from
                its own book, the rows that now cost under a dollar in all -> pre/fast "arbs".
  run_watch()   the watcher, every minute: each new candidate at the arb bar gets its other leg re-read from the feed (one market,
                one book: 1 credit) and a phone alert if the pair still pays. PLACES NOTHING; GETs only.
"""
import json
import os
from datetime import datetime, timedelta, timezone

import config as C
import direct

NEAR = 0.03             # watch a row when exchange side + best opposite side is under $1.03
MAX_ROWS = 300
AHEAD_H = 36           # Dec 24: was 24; on a night before an off day the next slate (Christmas) sat 33+ h out and was not watched
PROXY = {"draftkings", "fanduel"}       # DK Predictions / FanDuel Predicts prices are borrowed from their sportsbooks (opps.PROXY)
CHECKS_A_PASS = 4
DAY_MAX = 1500          # feed credits a Pacific day for re-checks (2 each for a prop: its market and the alternate one)
MIN_FILL = 50           # dollars on offer at the exchange leg, when the venue reports it
RETRY_MIN = 20
LEG = (0.10, 0.90)      # both legs' cost inside this: a 3c side of a far alternate has no size and no record


def _stat(mk):
    return str(mk or "").replace("player_", "").replace("batter_", "").replace("pitcher_", "").replace("_", " ")


def _label(mk, side, pt, player=None, team=None, home=None):
    if player:
        return f"{player} {side}{'' if pt is None else f' {pt:g}'} {_stat(mk)}"
    if "h2h" in (mk or ""):
        return f"{side} moneyline"
    if "spreads" in (mk or "") and pt is not None:           # a line's point is the home side's; the away side has the opposite sign
        own = pt if side == home else -pt
        return f"{side} {own:+g}" + ("" if mk in ("spreads", "alternate_spreads") else f" {_stat(mk.replace('alternate_', ''))}")
    return " ".join(x for x in [team if "team_totals" in (mk or "") else None, str(side), None if pt is None else f"{pt:g}", _stat(mk)] if x)


def _rows(game_docs, prop_docs):
    for d in game_docs:
        for l in d.get("lines") or []:
            yield d, l, l.get("market"), None, l.get("team")
    for d in prop_docs:
        for r in d.get("rows") or []:
            yield d, r, d.get("market"), r.get("player"), None


def watch(game_docs, prop_docs, now_iso, near=NEAR, max_rows=MAX_ROWS):
    """rows worth re-reading every minute, closest to an arb first: each names the exchange side (with the venue's own ids) and
    the best other venue's price on the opposite side as it stood at this run"""
    hi = (datetime.fromisoformat(now_iso.replace("Z", "+00:00")) + timedelta(hours=AHEAD_H)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for d, r, mk, player, team in _rows(game_docs, prop_docs):
        outs = r.get("outcomes") or []
        if len(outs) != 2 or not (now_iso < (d.get("commence") or "") <= hi):
            continue
        if "_q" in (mk or "") or "_h" in (mk or "")[-3:] or "_p" in (mk or "")[-3:]:       # period markets, as opps.find: venues settle them differently
            continue
        links, pt = d.get("links") or {}, r.get("point")
        qs = [q for q in r.get("quotes") or [] if not q.get("stale")]
        for q in qs:
            v = q.get("book")
            if v not in direct.VENUES or not q.get("venue"):         # an exchange he can use where he is (none away from California)
                continue
            for o in outs:
                o2 = outs[1 - outs.index(o)]
                pe, pe2 = (q.get("prices") or {}).get(o) or {}, (q.get("prices") or {}).get(o2) or {}
                if pe.get("cost") is None or not LEG[0] <= pe["cost"] <= LEG[1]:
                    continue
                ids = {k: pe[k] for k in ("kt", "nid", "lid", "pm") if pe.get(k)}
                if v == "novig":
                    if not (pe.get("nid") and pe2.get("nid")):
                        continue
                    ids["onid"] = pe2["nid"]
                if not ids:
                    continue
                best = None
                for q2 in qs:
                    p2 = (q2.get("prices") or {}).get(o2) or {}
                    if (q2.get("book") == v or not q2.get("venue") or q2.get("kind") == "dfs" or q2.get("book") in PROXY
                            or q2.get("book") in C.ARB_SKIP or p2.get("cost") is None or not LEG[0] <= p2["cost"] <= LEG[1]):
                        continue
                    if best is None or p2["cost"] < best[1]["cost"]:
                        best = (q2, p2)
                if not best or 1 - pe["cost"] - best[1]["cost"] <= -near:
                    continue
                q2, p2 = best
                own = lambda side: None if "h2h" in (mk or "") else (pt if side == d.get("home") else -pt) if "spreads" in (mk or "") and pt is not None else pt
                # the other leg's own ids: an exchange's for its direct read, Bovada's outcome id for a read of its game page
                oid = ({k: p2[k] for k in ("kt", "nid", "lid", "pm") if p2.get(k)} if q2["book"] in direct.VENUES else
                       {"bsid": p2["bsid"]} if p2.get("bsid") else {})
                who = player or (team if "team_totals" in (mk or "") else "") or ""
                stem = "|".join(["w", d["id"], mk or "", "" if pt is None else f"{pt:g}", who])
                out.append({"k": f"{stem}|{o}|{v}",
                            "book": v, "fair": (r.get("fair") or {}).get(o), **ids, "vl": links.get(v),
                            # closest first; a sportsbook on the other side ranks half a cent ahead (its price is the one
                            # no free read can refresh, and Bovada pairs are the ones Vince bets)
                            "_gap": 1 - pe["cost"] - p2["cost"] + (0 if q2["book"] in direct.VENUES else 0.005),
                            # a Polymarket leg's price is its top of book, size unread (Dec 23: 40 of 40 such "arbs" failed
                            # their re-check): those pairs take the slots the other pairs leave
                            "_pm": "polymarket_us" in (v, q2["book"]),
                            "w": {"o": o, "o2": o2, "c0": pe["cost"], "ob": q2["book"], "on": q2.get("name") or q2["book"], "oc": p2["cost"],
                                  "oam": p2.get("allInAm", p2.get("am")), "sp": d.get("sport"), "g": d["id"], "lg": d.get("league"),
                                  "mu": f"{d.get('away')} @ {d.get('home')}", "t": d.get("commence"), "mk": mk, "pt": pt, "pl": player, "tm": team,
                                  "lab": _label(mk, o, pt, player, team, d.get("home")), "olab": _label(mk, o2, pt, player, team, d.get("home")),
                                  "vl": links.get(v), "ovl": links.get(q2["book"]), "p": own(o), "p2": own(o2), **({"oid": oid} if oid else {}),
                                  # the other leg's own watch row, when it is an exchange too: its fresh price beats the stored one
                                  **({"ok": f"{stem}|{o2}|{q2['book']}"} if q2["book"] in direct.VENUES else {})}})
    out.sort(key=lambda x: (x["_pm"], -x["_gap"]))
    for x in out:
        x.pop("_gap"), x.pop("_pm")
    return out[:max_rows]


BV_EVERY_S = 55        # a watched game's Bovada page is read at most this often
BV_PAGES = 6           # pages a pass (a second apart): ~10 s of a pass, about 10 reads a minute over a busy board
BV_KEEP_S = 150        # a page's prices price pairs this long; older, the pair falls back to the last full pull's Bovada price
BV_COOL_S = 600        # a page that does not answer: no more reads for this long (some runners may be refused, as Novig refuses some)


def own_pages(src, q, st, now_ts, read=None, pages=BV_PAGES):
    """Bovada's own prices for the watched pairs whose other leg is Bovada: reads the game pages that are due, the page holding
    the pair closest to an arb first, and returns ({Bovada outcome id: its outcome on the page | None when the page no longer
    lists it}, pages read). st is the caller's state between passes ({"pages": {link: [time, outcomes]}, "stop": time}).
    Only pairs whose exchange side has a fresh price this pass make a page wanted. Unofficial, no sign-in, GETs only (bovada.py)"""
    if (src or {}).get("bvOff"):
        return {}, 0
    pg = st.setdefault("pages", {})
    want = {}                                   # page -> (how close its best pair is to an arb, the Bovada ids we hold on it)
    for r in (src or {}).get("rows") or []:
        w, v = r.get("w") or {}, (q or {}).get(r.get("k"))
        bs = (w.get("oid") or {}).get("bsid")
        if w.get("ob") != "bovada" or not bs or not w.get("ovl"):
            continue
        near, ids = want.get(w["ovl"], (-9.0, set()))
        ids.add(str(bs))
        if isinstance(v, dict) and v.get("c") is not None:
            near = max(near, 1 - v["c"] - w["oc"])
        want[w["ovl"]] = (near, ids)
    n = 0
    if now_ts >= st.get("stop", 0):
        if read is None:
            import bovada
            read = bovada.read
        due = sorted((p for p, (near, _) in want.items() if near > -9.0 and now_ts - pg.get(p, [0])[0] >= BV_EVERY_S), key=lambda p: -want[p][0])
        for p in due[:pages]:
            outs = read(p)
            if not outs:                        # refused, timed out or empty: stop asking for a while, keep what is still fresh
                st["stop"] = now_ts + BV_COOL_S
                break
            pg[p] = [now_ts, outs]
            n += 1
    own = {}
    for p in [p for p in pg if p not in want or now_ts - pg[p][0] > BV_KEEP_S]:
        del pg[p]
    for p, (t, outs) in pg.items():
        for bs in want[p][1]:
            own[bs] = outs.get(bs)
    return own, n


def candidates(src, q, now_iso, bar=0.01, own=None):
    """watch rows whose freshly read exchange price plus the other venue's price now leaves `bar` or more, best first. When the
    other venue is an exchange whose side was re-read in the same pass, its fresh price is used (both: True) and the pair is
    listed once. own = own_pages' result: a Bovada other leg whose page was read is priced at Bovada's own price (leg own: True),
    which can end a pair the last pull still shows or open one it does not"""
    out, done, rows = [], set(), {r["k"]: r for r in (src or {}).get("rows") or []}
    for r in rows.values():
        w, v = r.get("w"), (q or {}).get(r["k"])
        if not w or not isinstance(v, dict) or v.get("c") is None:
            continue
        mine, wh = False, {}        # the other leg is Bovada and its page was read this pass or just before (own_pages); wh: where it sits there
        ok = w.get("ok")
        if ok and ok in (q or {}):
            v2 = q[ok]
            if not isinstance(v2, dict) or v2.get("c") is None:      # the other exchange no longer offers its side
                continue
            if (ok, r["k"]) in done:
                continue
            oc, oam, both = v2["c"], v2.get("am"), True
        else:
            oc, oam, both, v2 = w["oc"], w["oam"], False, {}
            bs = str((w.get("oid") or {}).get("bsid") or "")
            if own and w["ob"] == "bovada" and bs in own:
                o = own[bs]
                if not o or not o.get("dec") or o["dec"] <= 1:                 # Bovada no longer lists the side
                    continue
                if o.get("pt") is not None and w.get("p2") is not None and abs(abs(o["pt"]) - abs(w["p2"])) > 0.01:
                    continue                                                    # its line moved: not this bet any more
                oc, mine = round(1 / o["dec"], 6), True
                oam = _am_int(oc)
                wh = where_of(o)
        tot = v["c"] + oc
        profit = 1 / tot - 1 if tot > 0 else 0
        if profit < bar:
            continue
        done.add((r["k"], ok))
        o2 = rows.get(ok) or {}
        spec = {"gameId": w["g"], "market": w["mk"], "player": w["pl"], **({"team": w["tm"]} if w.get("tm") else {})}     # as the ledger names a bet
        leg = {"book": r["v"], "name": C.book(r["v"]).get("name", r["v"]), "label": w["lab"], "side": w["o"], "point": w.get("p"), "cost": v["c"],
               "am": v.get("am") if v.get("am") is not None else _am_int(v["c"]), "dec": round(1 / v["c"], 4), "fair": r.get("f"),
               "exch": True, "vl": w.get("vl"), **spec, **{k: r[k] for k in ("kt", "nid", "lid", "pm") if r.get(k)},
               **({"avail": v["av"]} if v.get("av") is not None else {})}
        ids2 = {k: o2[k] for k in ("kt", "nid", "lid", "pm") if o2.get(k)} if both else (w.get("oid") or {})
        leg2 = {"book": w["ob"], "name": w["on"], "label": w["olab"], "side": w["o2"], "point": w.get("p2"), "cost": oc,
                "am": oam if oam is not None else _am_int(oc), "dec": round(1 / oc, 4), "vl": w.get("ovl"), **spec,
                **({"fair": round(1 - r["f"], 4)} if r.get("f") is not None else {}),
                **({"exch": True, **ids2} if w["ob"] in direct.VENUES else {"bsid": ids2["bsid"]} if ids2.get("bsid") else {}),
                **({"avail": v2["av"]} if v2.get("av") is not None else {}), **({"own": True, **wh} if mine else {})}
        avs = [x for x in ([v.get("av"), v2.get("av")] if both else [v.get("av")]) if x is not None]
        out.append({"k": r["k"], "kind": "arb", "at": now_iso, "profit": round(profit, 6), "av": min(avs) if avs else None, "both": both,
                    "gameId": w["g"], "league": w["lg"], "sport": w["sp"],
                    "matchup": w["mu"], "commence": w["t"], "market": w["mk"], "point": w["pt"], "player": w["pl"], "team": w.get("tm"),
                    "stakes": [round(v["c"] / tot, 4), round(oc / tot, 4)], "legs": [leg, leg2]})
    # sized pairs first: a Polymarket leg with no size read is a top-of-book price until its book is read (run_watch does that)
    out.sort(key=lambda x: (any(l["book"] == "polymarket_us" and l.get("avail") is None for l in x["legs"]), -x["profit"]))
    return out


def markets(cand):
    """the feed markets to ask for when re-reading a candidate's other leg: a prop at a ladder number sits in the book's
    "<market>_alternate" market, so both keys (as oppverify does)"""
    import oppverify
    return oppverify._markets({"market": cand.get("market"), "legs": cand.get("legs") or []})


def book_cost(payload, cand):
    """the other leg's all-in cost in a fresh feed payload (None when that book no longer lists the side). Matched the way the
    full run's re-check matches a leg (oppverify.match_leg: base and alternate market keys, the side's own number, Yes / No
    props), not by the exact market key: Dec 23, the scan's first morning, 46 re-checks passed none because ladder numbers
    live under the alternate key"""
    q = book_quote(payload, cand)
    return q["cost"] if q else None


def book_quote(payload, cand, now=None):
    """the other leg's quote in a fresh feed payload: {cost, am, avail, bookAge (minutes since the feed last read it; needs now)}"""
    import oppverify
    leg = dict(cand["legs"][1])
    leg.setdefault("market", cand.get("market"))
    return oppverify.match_leg(payload, leg, cand.get("player"), now)


def reason(v):
    """one word for what a re-check found: held | moved | gone | size | other"""
    why = (v or {}).get("why") or ""
    return "held" if (v or {}).get("ok") else "gone" if "no longer lists" in why else "moved" if "moved" in why else "size" if "only has" in why else "other"


def recheck(cand, payload, bar, now=None):
    """does the pair still pay `bar` with the other leg at its price in this fresh payload? age = minutes since the feed last
    read that price (None when the payload gives no time, or no `now`): the feed re-reads a sportsbook's props every few
    minutes at best, so "fresh payload" is not "fresh price". Nothing is held on age: the alert says it"""
    q, name = book_quote(payload, cand, now), cand["legs"][1]["name"]
    if q is None:
        return {"ok": False, "why": f"{name} no longer lists it"}
    oc = q["cost"]
    profit = 1 / (cand["legs"][0]["cost"] + oc) - 1
    return {"ok": profit >= bar, "profit": round(profit, 6), "oc": oc, "age": q.get("bookAge"),
            "why": "" if profit >= bar else f"{name} moved to {oc * 100:.1f}c: {profit * 100:+.1f}% now"}


def where_of(o):
    """the group, market and outcome names Bovada's page gives an outcome (bovada.outcomes), as leg fields bvg / bvm / bvo"""
    o = o or {}
    return {k: v for k, v in (("bvg", o.get("grp")), ("bvm", o.get("mkt")), ("bvo", o.get("desc"))) if v} if o.get("mkt") else {}


def recheck_own(cand, outs, bar):
    """the same question answered from the sportsbook's own page (bovada.read: prices by its outcome id) instead of the feed's
    copy: no age, no credit. A page that shows the id at another number is a line that moved (not this bet any more)"""
    b = cand["legs"][1]
    o, name = (outs or {}).get(str(b.get("bsid"))), b["name"]
    if not o or not o.get("dec") or o["dec"] <= 1:
        return {"ok": False, "why": f"{name} no longer lists it", "src": "own"}
    if o.get("pt") is not None and b.get("point") is not None and abs(abs(o["pt"]) - abs(b["point"])) > 0.01:
        return {"ok": False, "why": f"{name} moved its line to {abs(o['pt']):g}", "src": "own"}
    oc = round(1 / o["dec"], 6)
    profit = 1 / (cand["legs"][0]["cost"] + oc) - 1
    return {"ok": profit >= bar, "profit": round(profit, 6), "oc": oc, "age": 0, "src": "own", "where": where_of(o),
            "why": "" if profit >= bar else f"{name} moved to {oc * 100:.1f}c: {profit * 100:+.1f}% now"}


def fresh(st, cands, now_iso, min_profit, limit=None):
    """the candidates at the bar that were not handled in the last 6 hours, at most `limit` of them, in the order given
    (marks the ones returned as handled; the rest wait for the next pass)"""
    cut = (datetime.fromisoformat(now_iso.replace("Z", "+00:00")) - timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
    seen = st["seen"] = {k: t for k, t in (st.get("seen") or {}).items() if t > cut}
    out = [c for c in cands if c["profit"] >= min_profit and c["k"] not in seen][:limit]
    for c in out:
        seen[c["k"]] = now_iso
    return out


def _am_int(cost):
    """American odds for an all-in cost"""
    if not cost or not 0 < cost < 1:
        return None
    return -round(100 * cost / (1 - cost)) if cost >= 0.5 else round(100 * (1 - cost) / cost)


GONE_MIN = 3            # an arb not seen for this long has ended


def _ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def track(st, arbs, now):
    """follow each arb the scan finds from its first pass to its last (st["open"]); returns the rows of the ones that ended:
    {k, day (Pacific day first seen), first, last, life (min), best, n (passes), v (venues), lg, mk, prop, lead (min to the start),
    av, lab, sent}. The record of what the minute scan finds, when, and for how long (track/arbscan/<day>.jsonl)"""
    op = st.setdefault("open", {})
    for c in arbs or []:
        e = op.get(c["k"])
        if e is None:
            lead = round((_ts(c["commence"]) - _ts(c["at"])).total_seconds() / 60) if c.get("commence") else None
            e = op[c["k"]] = {"k": c["k"], "first": c["at"], "last": None, "best": c["profit"], "n": 0, "v": sorted(l["book"] for l in c["legs"]),
                              "lg": c.get("league"), "mk": c.get("market"), "prop": bool(c.get("player")), "lead": lead, "av": c.get("av"),
                              "lab": c["legs"][0].get("label"), "t": c.get("commence")}
        if e["last"] != c["at"]:               # a new read, not the same one looked at twice
            e["last"], e["n"], e["best"] = c["at"], e["n"] + 1, max(e["best"], c["profit"])
    done = []
    for k, e in list(op.items()):
        if (now - _ts(e["last"])).total_seconds() > GONE_MIN * 60 or (e.get("t") and _ts(e["t"]) <= now):
            del op[k]
            e.pop("t", None)
            done.append({**e, "best": round(e["best"], 4), "life": round((_ts(e["last"]) - _ts(e["first"])).total_seconds() / 60),
                         "day": (_ts(e["first"]) - timedelta(hours=8)).strftime("%Y-%m-%d")})
    return done


def day_summary(rows, bar=0.03):
    """a day of the scan's record in a few lines for the morning digest"""
    rows = list({r["k"] + r["first"]: r for r in rows}.values())
    top = [r for r in rows if r.get("best", 0) >= bar]
    if not rows:
        return {"n": 0, "seen": 0, "sent": 0, "life": None, "lines": []}
    lives = sorted(r.get("life") or 0 for r in top)
    life = None if not lives else lives[len(lives) // 2] if len(lives) % 2 else round((lives[len(lives) // 2 - 1] + lives[len(lives) // 2]) / 2)
    pairs = {}
    for r in top:
        k = " + ".join(C.book(v).get("name", v) for v in r.get("v") or [])
        pairs[k] = pairs.get(k, 0) + 1
    sent = len([1 for r in rows if r.get("sent")])
    lines = [f"Minute scan: {len(top)} at {bar * 100:.0f}%+ ({len(rows)} seen at 1%+)" + (f", median life {life} min" if life is not None else "")
             + f", {sent} alerted"]
    if pairs:
        lines.append("  " + ", ".join(f"{k} {n}" for k, n in sorted(pairs.items(), key=lambda x: -x[1])[:4]))
    return {"n": len(top), "seen": len(rows), "sent": sent, "life": life, "lines": lines}


HIT_MIN = 15


def hits(st, now):
    """the arbs alerted in the last HIT_MIN minutes, as the site shows them (re-checked, first on the Arbs tab)"""
    cut = (now - timedelta(minutes=HIT_MIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [h for h in st.get("hits") or [] if (h.get("verified") or {}).get("at", "") > cut]


def _am(cost):
    return "?" if not cost or not 0 < cost < 1 else (f"-{round(100 * cost / (1 - cost))}" if cost >= 0.5 else f"+{round(100 * (1 - cost) / cost)}")


def _poly_sizes(c, gw):
    """a Polymarket leg's fast read has a price but no size: read its book (polydepth), and put the book's best price and the
    dollars at it on the leg. False when a leg can't be read or holds under MIN_FILL (alerts never lean on an unsized Polymarket price)"""
    import polydepth
    for l in c["legs"]:
        if l["book"] != "polymarket_us":
            continue
        if not l.get("pm"):
            return False
        slug, _, side = l["pm"].rpartition(":")
        d = polydepth.depth(gw.book(slug), side == "long", MIN_FILL)      # priced where MIN_FILL dollars fill, not at a top holding cents
        if not d or d["avail"] < MIN_FILL:
            return False
        l.update(cost=d["cost"], dec=round(1 / d["cost"], 4), am=d["am"], avail=d["avail"])
    return True


def oppverify_old():
    import oppverify
    return oppverify.OLD_MIN


def run_watch(data_dir, now, arbs, api, log=print, gw=None):
    """the watcher's part, once a minute: arbs = the fast pass's candidates (pre/fast "arbs"). Keeps the scan's record
    (track/arbscan/<day>.jsonl) and sends the alerts. Returns alerts sent."""
    import alerts
    cfg = alerts._cfg(data_dir) or {}
    fn = os.path.join(data_dir, "latest", "arbscan_state.json")
    try:
        st = json.load(open(fn))
    except Exception:
        st = {}
    if not arbs and not st.get("open"):
        return 0
    day = (now - timedelta(hours=8)).strftime("%Y-%m-%d")
    if st.get("day") != day:
        st.update(day=day, used=0, checked=0, sent=0)
    now_iso, bar, n = now.strftime("%Y-%m-%dT%H:%M:%SZ"), cfg.get("minArb", 0.03), 0
    recent = (now - timedelta(minutes=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    arbs = [c for c in arbs or [] if (c.get("at") or "") >= recent and (c.get("commence") or "9") > now_iso]
    ended = track(st, arbs, now)
    live = [c for c in arbs if c.get("av") is None or c["av"] >= MIN_FILL] if cfg.get("topic") and cfg.get("minuteScan") is not False else []
    st.setdefault("seen", {})
    if st.get("resDay") != day:
        st.update(resDay=day, res={}, ages={}, bv={})
    if st.get("resDay") == day and "bv" not in st:
        st["bv"] = {}
    res, looked, ages = st.setdefault("res", {}), {}, st.setdefault("ages", {})
    pages = {}                  # Bovada game pages read this pass (one call a game)
    def note(word):
        res[word] = res.get(word, 0) + 1
        looked[word] = looked.get(word, 0) + 1
    for c in fresh(st, live, now_iso, bar, limit=CHECKS_A_PASS):
        if st.get("used", 0) >= DAY_MAX:
            break
        try:
            later = (now - timedelta(hours=6) + timedelta(minutes=RETRY_MIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
            if any(l["book"] == "polymarket_us" for l in c["legs"]):
                import polydepth
                c = {**c, "legs": [dict(l) for l in c["legs"]]}
                gw = gw or polydepth.Gateway(max_calls=6, log=log)
                if not _poly_sizes(c, gw):
                    st["seen"][c["k"]] = later
                    note("size")
                    continue
                avs = [l["avail"] for l in c["legs"] if l.get("avail") is not None]
                c.update(profit=round(1 / sum(l["cost"] for l in c["legs"]) - 1, 6), av=min(avs) if avs else None,
                         both=c.get("both") or all(l.get("exch") for l in c["legs"]) and c["legs"][1]["book"] == "polymarket_us")
                if c["profit"] < bar:
                    st["seen"][c["k"]] = later
                    note("moved")
                    continue
            a, b = c["legs"]
            if c.get("both"):                       # two exchanges, both just read from their own books: nothing for the feed to add
                v = {"ok": True, "profit": c["profit"], "oc": b["cost"]}
            else:
                # Bovada's own game page first (Dec 23: the feed's copy of its props is minutes old; the page is now, and free).
                # Not readable from this runner, or no id on the leg: the feed re-check, as before
                outs = None
                if b["book"] == "bovada" and b.get("bsid") and cfg.get("bovadaDirect") is not False:
                    import bovada
                    outs = bovada.read(b.get("vl"), pages)
                    word = "ok" if outs else "fail"
                    st.setdefault("bv", {})[word] = st.setdefault("bv", {}).get(word, 0) + 1
                if outs:
                    v = recheck_own(c, outs, bar)
                else:
                    used0 = api.used_run
                    pay = api.event_odds(c["sport"], c["gameId"], markets(c), bookmakers=[b["book"]])
                    st["used"] = st.get("used", 0) + (api.used_run - used0)
                    st["checked"] = st.get("checked", 0) + 1
                    v = recheck(c, pay, bar, now)
            note(reason(v))
            if not v["ok"]:             # look again in RETRY_MIN: by then a full run or the arb sweep has the venue's new price
                st["seen"][c["k"]] = later
                continue
            tot = a["cost"] + v["oc"]
            size = f"\n${c['av']:,.0f} on offer" + ("" if c.get("both") else f" at {a['name']}") if c.get("av") is not None else ""
            import oppverify
            age, own = v.get("age"), v.get("src") == "own"
            old = age is not None and age > oppverify.OLD_MIN
            if not c.get("both"):           # how old the sportsbook's price was in each alert sent today (the log line says it)
                word = "live" if own else "old" if old else "fresh" if age is not None else "noage"
                ages[word] = ages.get(word, 0) + 1
            how = (f"{a['name']} and {b['name']} both read from their own books in the last minute." if c.get("both") else
                   f"{a['name']} read from its own book in the last minute. "
                   + (f"{b['name']} read from its own page just now." + (f" {oppverify.where_line({**b, **(v.get('where') or {})})}." if (v.get("where") or {}).get("bvm") else "") if own else
                      oppverify.age_line(b["name"], age) or f"{b['name']} re-checked just now.") + ("" if old else " Place the sportsbook leg first."))
            # where the value sits at our fair: one side at 2%+ and the other not = that leg alone is the +EV bet, the pair the lock
            evs = [None if l.get("fair") is None else l["fair"] / cost - 1 for l, cost in ((a, a["cost"]), (b, v["oc"]))]
            good = [i for i, e in enumerate(evs) if e is not None and e >= 0.02]
            if len(good) == 1 and None not in evs:
                how += f"\nValue at our fair is on {(a, b)[good[0]]['name']}'s side (EV {evs[good[0]] * 100:+.1f}%)."
            tag = "" if c.get("both") else f"{b['name']} live" if own else oppverify.age_tag(b["name"], age)
            alerts._post(cfg, f"ARB +{v['profit'] * 100:.1f}% (minute scan" + (f", {tag}" if tag else "") + ")",
                         f"{c['league']} {c['matchup']}\n{a['label']} {_am(a['cost'])} @ {a['name']} ({a['cost'] / tot * 100:.0f}%) | "
                         f"{b['label']} {_am(v['oc'])} @ {b['name']} ({v['oc'] / tot * 100:.0f}%){size}\n{how}",
                         tags="moneybag,stopwatch", priority=4, click=cfg.get("click", "https://slate-ledger.web.app") + "/#/bet/arbs",
                         actions=alerts.arb_actions(c))
            st["sent"] = st.get("sent", 0) + 1
            # kept HIT_MIN minutes for the site (pre/arbsent): the pair with the other leg at the price just re-read
            st.setdefault("hits", []).append({**c, "profit": v["profit"], "verified": {"ok": True, "at": now_iso},
                                              "legs": [a, {**b, "cost": v["oc"], "dec": round(1 / v["oc"], 4), "am": _am_int(v["oc"]), "age": 0,
                                                                     **({"bookAge": age} if age is not None else {}), **({"own": True, **(v.get("where") or {})} if own else {})}]})
            if c["k"] in st.get("open", {}):
                st["open"][c["k"]]["sent"] = True
                if age is not None:             # how old the sportsbook's price was when the alert went: the record can then
                    st["open"][c["k"]]["ba"] = age      # say which ages turn out wrong (track/arbscan rows carry it)
            n += 1
        except Exception as e:
            log(f"minute scan: re-check failed ({type(e).__name__})")
    st["hits"] = hits(st, now)
    for r in ended:
        os.makedirs(os.path.join(data_dir, "track", "arbscan"), exist_ok=True)
        with open(os.path.join(data_dir, "track", "arbscan", r["day"] + ".jsonl"), "a") as f:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
    json.dump(st, open(fn, "w"), separators=(",", ":"))
    if looked:
        log(f"minute scan: {sum(looked.values())} looked at ({', '.join(f'{v} {k}' for k, v in sorted(looked.items()))}), {n} alert(s) sent; "
            f"today {st.get('checked', 0)} re-checked, {st.get('used', 0)} credits, {st.get('sent', 0)} sent"
            + (f" (sportsbook price {ages.get('live', 0)} from its own page, {ages.get('fresh', 0)} fresh in the feed, {ages.get('old', 0)} over {oppverify_old()} min old)" if ages else "")
            + (f"; Bovada's page read {st['bv'].get('ok', 0)}, not readable {st['bv'].get('fail', 0)}" if st.get("bv") else ""))
    return n
