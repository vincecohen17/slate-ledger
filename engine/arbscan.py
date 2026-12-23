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
AHEAD_H = 24
PROXY = {"draftkings", "fanduel"}       # DK Predictions / FanDuel Predicts prices are borrowed from their sportsbooks (opps.PROXY)
CHECKS_A_PASS = 3
DAY_MAX = 500           # feed credits a Pacific day for re-checks (1 each)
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
        links, pt = d.get("links") or {}, r.get("point")
        qs = [q for q in r.get("quotes") or [] if not q.get("stale")]
        for q in qs:
            v = q.get("book")
            if v not in direct.VENUES:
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
                            or p2.get("cost") is None or not LEG[0] <= p2["cost"] <= LEG[1]):
                        continue
                    if best is None or p2["cost"] < best[1]["cost"]:
                        best = (q2, p2)
                if not best or 1 - pe["cost"] - best[1]["cost"] <= -near:
                    continue
                q2, p2 = best
                who = player or (team if "team_totals" in (mk or "") else "") or ""
                stem = "|".join(["w", d["id"], mk or "", "" if pt is None else f"{pt:g}", who])
                out.append({"k": f"{stem}|{o}|{v}",
                            "book": v, "fair": (r.get("fair") or {}).get(o), **ids, "vl": links.get(v),
                            # closest first; a sportsbook on the other side ranks half a cent ahead (its price is the one
                            # no free read can refresh, and Bovada pairs are the ones Vince bets)
                            "_gap": 1 - pe["cost"] - p2["cost"] + (0 if q2["book"] in direct.VENUES else 0.005),
                            "w": {"o": o, "o2": o2, "c0": pe["cost"], "ob": q2["book"], "on": q2.get("name") or q2["book"], "oc": p2["cost"],
                                  "oam": p2.get("allInAm", p2.get("am")), "sp": d.get("sport"), "g": d["id"], "lg": d.get("league"),
                                  "mu": f"{d.get('away')} @ {d.get('home')}", "t": d.get("commence"), "mk": mk, "pt": pt, "pl": player, "tm": team,
                                  "lab": _label(mk, o, pt, player, team, d.get("home")), "olab": _label(mk, o2, pt, player, team, d.get("home")),
                                  "vl": links.get(v), "ovl": links.get(q2["book"]),
                                  # the other leg's own watch row, when it is an exchange too: its fresh price beats the stored one
                                  **({"ok": f"{stem}|{o2}|{q2['book']}"} if q2["book"] in direct.VENUES else {})}})
    out.sort(key=lambda x: -x["_gap"])
    for x in out:
        x.pop("_gap")
    return out[:max_rows]


def candidates(src, q, now_iso, bar=0.01):
    """watch rows whose freshly read exchange price plus the other venue's price now leaves `bar` or more, best first. When the
    other venue is an exchange whose side was re-read in the same pass, its fresh price is used (both: True) and the pair is
    listed once"""
    out, done, rows = [], set(), {r["k"]: r for r in (src or {}).get("rows") or []}
    for r in rows.values():
        w, v = r.get("w"), (q or {}).get(r["k"])
        if not w or not isinstance(v, dict) or v.get("c") is None:
            continue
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
        tot = v["c"] + oc
        profit = 1 / tot - 1 if tot > 0 else 0
        if profit < bar:
            continue
        done.add((r["k"], ok))
        o2 = rows.get(ok) or {}
        leg = {"book": r["v"], "name": C.book(r["v"]).get("name", r["v"]), "label": w["lab"], "side": w["o"], "cost": v["c"], "am": v.get("am"),
               "exch": True, "vl": w.get("vl"), **{k: r[k] for k in ("kt", "nid", "lid", "pm") if r.get(k)}}
        leg2 = {"book": w["ob"], "name": w["on"], "label": w["olab"], "side": w["o2"], "cost": oc, "am": oam, "vl": w.get("ovl"),
                **({"exch": True, **{k: o2[k] for k in ("kt", "nid", "lid", "pm") if o2.get(k)}} if both else {})}
        avs = [x for x in ([v.get("av"), v2.get("av")] if both else [v.get("av")]) if x is not None]
        out.append({"k": r["k"], "at": now_iso, "profit": round(profit, 6), "av": min(avs) if avs else None, "both": both,
                    "gameId": w["g"], "league": w["lg"], "sport": w["sp"],
                    "matchup": w["mu"], "commence": w["t"], "market": w["mk"], "point": w["pt"], "player": w["pl"], "team": w.get("tm"),
                    "stakes": [round(v["c"] / tot, 4), round(oc / tot, 4)], "legs": [leg, leg2]})
    out.sort(key=lambda x: -x["profit"])
    return out


def book_cost(payload, cand):
    """the other leg's all-in cost in a one-market feed payload (None when that book no longer lists the side)"""
    import build
    leg = cand["legs"][1]
    for bm in (payload or {}).get("bookmakers") or []:
        if bm.get("key") != leg["book"]:
            continue
        for m in bm.get("markets") or []:
            if m.get("key") != cand["market"]:
                continue
            for o in m.get("outcomes") or []:
                if o.get("name") != leg["side"] or (cand.get("player") and o.get("description") != cand["player"]):
                    continue
                if cand.get("point") is not None and (o.get("point") is None or abs(abs(o["point"]) - abs(cand["point"])) > 1e-9):
                    continue
                if not o.get("price") or o["price"] <= 1:
                    continue
                return build._price_entry(o["price"], C.book(leg["book"]).get("fee"), None)["cost"]
    return None


def recheck(cand, payload, bar):
    """does the pair still pay `bar` with the other leg at its price in this fresh payload?"""
    oc, name = book_cost(payload, cand), cand["legs"][1]["name"]
    if oc is None:
        return {"ok": False, "why": f"{name} no longer lists it"}
    profit = 1 / (cand["legs"][0]["cost"] + oc) - 1
    return {"ok": profit >= bar, "profit": round(profit, 6), "oc": oc,
            "why": "" if profit >= bar else f"{name} moved to {oc * 100:.1f}c: {profit * 100:+.1f}% now"}


def fresh(st, cands, now_iso, min_profit):
    """the candidates at the bar that were not handled in the last 6 hours (marks them handled)"""
    cut = (datetime.fromisoformat(now_iso.replace("Z", "+00:00")) - timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
    seen = st["seen"] = {k: t for k, t in (st.get("seen") or {}).items() if t > cut}
    out = [c for c in cands if c["profit"] >= min_profit and c["k"] not in seen]
    for c in out:
        seen[c["k"]] = now_iso
    return out


def _am(cost):
    return "?" if not cost or not 0 < cost < 1 else (f"-{round(100 * cost / (1 - cost))}" if cost >= 0.5 else f"+{round(100 * (1 - cost) / cost)}")


def run_watch(data_dir, now, arbs, api, log=print):
    """the watcher's part, once a minute: arbs = the fast pass's candidates (pre/fast "arbs"). Returns alerts sent."""
    import alerts
    cfg = alerts._cfg(data_dir)
    if not cfg or not cfg.get("topic") or cfg.get("minuteScan") is False or not arbs:
        return 0
    fn = os.path.join(data_dir, "latest", "arbscan_state.json")
    try:
        st = json.load(open(fn))
    except Exception:
        st = {}
    day = (now - timedelta(hours=8)).strftime("%Y-%m-%d")
    if st.get("day") != day:
        st.update(day=day, used=0, checked=0, sent=0)
    now_iso, bar, n = now.strftime("%Y-%m-%dT%H:%M:%SZ"), cfg.get("minArb", 0.03), 0
    recent = (now - timedelta(minutes=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    live = [c for c in arbs if (c.get("at") or "") >= recent and (c.get("commence") or "9") > now_iso and (c.get("av") is None or c["av"] >= MIN_FILL)]
    for c in fresh(st, live, now_iso, bar)[:CHECKS_A_PASS]:
        if st.get("used", 0) >= DAY_MAX:
            break
        try:
            a, b = c["legs"]
            if c.get("both"):                       # two exchanges, both just read from their own books: nothing for the feed to add
                v = {"ok": True, "profit": c["profit"], "oc": b["cost"]}
            else:
                used0 = api.used_run
                pay = api.event_odds(c["sport"], c["gameId"], [c["market"]], bookmakers=[b["book"]])
                st["used"] = st.get("used", 0) + (api.used_run - used0)
                st["checked"] = st.get("checked", 0) + 1
                v = recheck(c, pay, bar)
            if not v["ok"]:             # look again in RETRY_MIN: by then a full run or the arb sweep has the venue's new price
                st["seen"][c["k"]] = (now - timedelta(hours=6) + timedelta(minutes=RETRY_MIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
                continue
            tot = a["cost"] + v["oc"]
            size = f"\n${c['av']:,.0f} on offer" + ("" if c.get("both") else f" at {a['name']}") if c.get("av") is not None else ""
            how = (f"{a['name']} and {b['name']} both read from their own books in the last minute." if c.get("both") else
                   f"{a['name']} read from its own book in the last minute; {b['name']} re-checked just now. Place the sportsbook leg first.")
            alerts._post(cfg, f"ARB +{v['profit'] * 100:.1f}% (minute scan)",
                         f"{c['league']} {c['matchup']}\n{a['label']} {_am(a['cost'])} @ {a['name']} ({a['cost'] / tot * 100:.0f}%) | "
                         f"{b['label']} {_am(v['oc'])} @ {b['name']} ({v['oc'] / tot * 100:.0f}%){size}\n{how}",
                         tags="moneybag,stopwatch", priority=4, click=cfg.get("click", "https://slate-ledger.web.app") + "/#/bet/arbs",
                         actions=alerts.arb_actions(c))
            st["sent"] = st.get("sent", 0) + 1
            n += 1
        except Exception as e:
            log(f"minute scan: re-check failed ({type(e).__name__})")
    json.dump(st, open(fn, "w"), separators=(",", ":"))
    if n:
        log(f"minute scan: {n} arb alert(s) sent ({st.get('checked', 0)} re-checked, {st.get('used', 0)} credits today)")
    return n
