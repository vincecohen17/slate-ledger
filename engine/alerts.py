"""Phone alerts through ntfy (free; the ntfy app subscribes to a private topic name).

The topic lives only in the private data repo (config/alerts.json), never in this public repo or the logs:
  {"topic": "...", "quietStart": 23, "quietEnd": 7, "minScore": 0.04, "results": false, "click": "https://slate-ledger.web.app"}
Each run sends at most one message per kind, and each item once (latest/alerts_state.json):
  - new strong edges: logic agrees, not an estimated fair, rank score >= minScore, track record not negative
  - arbs and middles that pass the sanity check
  - (results: true) bets that just graded
Quiet hours (Pacific) hold edges back; arbs still go out (they don't wait).
"""
import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone

import config as C
from opps import THIN


def _cfg(data_dir):
    try:
        return json.load(open(os.path.join(data_dir, "config", "alerts.json")))
    except Exception:
        return None


def _state(data_dir):
    try:
        return json.load(open(os.path.join(data_dir, "latest", "alerts_state.json")))
    except Exception:
        return {"sent": {}}


def _save(data_dir, st, now):
    cut = (now - timedelta(hours=36)).isoformat()
    st["sent"] = {k: v for k, v in st["sent"].items() if v > cut}
    json.dump(st, open(os.path.join(data_dir, "latest", "alerts_state.json"), "w"), separators=(",", ":"))


def _acts(pairs):
    """ntfy action buttons (at most 3) as its JSON header: each opens a link. ASCII only (it rides in an HTTP header)."""
    out = [{"action": "view", "label": lab.encode("ascii", "ignore").decode()[:40], "url": url} for lab, url in pairs if url][:3]
    return json.dumps(out) if out else None


def arb_actions(o):
    """a button per leg that opens it at its venue: the sportsbook leg first (its price is the one that disappears, so it is
    placed first), then the exchange with the bet in its slip where the venue has such a link"""
    legs = sorted(o.get("legs") or [], key=lambda l: 1 if l.get("exch") else 0)
    pairs = [(l, C.open_link(l, phone=True)) for l in legs]      # alerts are read on the phone
    return _acts((f"{i + 1}. {l.get('name') or l['book']}{' slip' if C.slip_link(l) else ''}", u) for i, (l, u) in enumerate(p for p in pairs if p[1]))


def edge_actions(edges):
    """a button for each of the first three edges that has a link: straight to the bet slip, or the game's page"""
    return _acts((f"{e.get('bookName') or e['book']}: {e.get('label') or ''}", C.open_link(e, phone=True)) for e in edges)


def _post(cfg, title, body, tags="", priority=3, click=None, actions=None):
    req = urllib.request.Request(f"https://ntfy.sh/{cfg['topic']}", data=body.encode("utf-8"), method="POST",
                                 headers={"Title": title.encode("ascii", "ignore").decode(), "Tags": tags, "Priority": str(priority),
                                          **({"Click": click} if click else {}), **({"Actions": actions} if actions else {})})
    urllib.request.urlopen(req, timeout=10).read()


def _quiet(cfg, now):
    from zoneinfo import ZoneInfo
    h = now.astimezone(ZoneInfo("America/Los_Angeles")).hour       # Pacific, standard and daylight time
    a, b = cfg.get("quietStart", 23), cfg.get("quietEnd", 7)
    return (h >= a or h < b) if a > b else (a <= h < b)


def _am(x):
    return "" if x is None else (f"+{x}" if x > 0 else str(x))


# ---- proven-only alerts (Dec 16, Vince: "only notifs for stuff that is proven working"). An edge, lag or steam alert goes out
# only when the edge fits a Methods-board method that is adopted AND that method's own record for this kind of bet (game line,
# prop, pick'em) is proven: PROVE_GAMES+ games, ROI above zero, ROI t >= PROVE_T clustered by game. The first read showed why
# the kind matters: Price edge 5%+ props +17% (t 3.4) while its game lines ran -12%, and most edge alerts were game lines.
PROVE_GAMES, PROVE_T = 100, 2.0


def pregame(e, now):
    """the edge's game has not started (a row with no start time is left to the other checks)"""
    return (e.get("commence") or "9") > now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _proof(data_dir):
    try:
        M = json.load(open(os.path.join(data_dir, "stats", "methods.json")))
        return {m["key"]: m for m in M.get("methods") or [] if m.get("status") == "adopted"}
    except Exception:
        return {}


def _kind(e):
    return "pick'em" if e.get("pickem") else "prop" if e.get("player") else "line"


def _cell_ok(c):
    return bool(c) and (c.get("games") or 0) >= PROVE_GAMES and (c.get("roi") or 0) > 0 and (c.get("roiT") or 0) >= PROVE_T


def proven(e, proof):
    """[(method key, name, record for this kind)] for the adopted methods this edge fits whose record on its kind is proven"""
    import methods
    r = {"edge": e.get("edge") or 0, "est": e.get("est"), "model": e.get("model"), "kind": _kind(e), "sup": e.get("support"),
         "steam": e.get("fairMove"), "wk": (e.get("why") or {}).get("k"), "venue": e.get("book"), "fw": e.get("fairWeight"),
         "mu": e.get("muted") or None}
    out = []
    for key, name, _d, src, rule in methods.METHODS:
        if src != "edges" or key not in proof or key.startswith("take") or key == "alerted":
            continue
        try:
            if not rule(r):
                continue
        except Exception:
            continue
        c = (proof[key].get("byKind") or {}).get(r["kind"])
        if _cell_ok(c):
            out.append((key, name, c))
    out.sort(key=lambda x: -(x[2].get("roiT") or 0))
    return out


def _why_line(hits, kind):
    k, name, c = hits[0]
    kn = {"line": "game lines", "prop": "props", "pick'em": "pick'em"}[kind]
    return f"  proven: {name} on {kn}, {(c['roi'] or 0) * 100:+.1f}% over {c['games']} games (t {c['roiT']})"


def _log_sent(data_dir, now, kind, e, hits=()):
    """track/alerts/sent.jsonl: what went out, so methods.py grades the alerts themselves ("Phone alerts sent")"""
    try:
        fn = os.path.join(data_dir, "track", "alerts", "sent.jsonl")
        os.makedirs(os.path.dirname(fn), exist_ok=True)
        with open(fn, "a") as f:
            f.write(json.dumps({"t": now.isoformat(), "kind": kind, "gid": e.get("gameId"), "market": e.get("market"), "side": e.get("side"),
                                "point": e.get("point"), "player": e.get("player"), "book": e.get("book"), "edge": e.get("edge"),
                                "methods": [h[0] for h in hits]}) + "\n")
    except Exception:
        pass


def send(data_dir, now, edges=(), opps=(), graded=(), log=print):
    cfg = _cfg(data_dir)
    if not cfg or not cfg.get("topic"):
        return 0
    st = _state(data_dir)
    t = now.isoformat()
    click = cfg.get("click", "https://slate-ledger.web.app")
    n = 0
    try:
        # arbs and middles: go out any time
        fresh = []
        for o in opps:
            if not (o.get("verified") or {}).get("ok"):
                continue           # Nov 29: only opps re-pulled live from both venues this run (oppverify.py) go out
            # Dec 23: a pair that just passed its live re-check goes out even while the market is moving (that is when an arb
            # opens: one venue has not followed yet); the alert says so. Any other doubt still holds it
            moving = bool(o.get("why")) and all(w.startswith("market on the move") for w in o["why"])
            if o.get("suspect") or o.get("thin") or not (o.get("confirmed", True) or moving):
                continue           # thin: the exchanges only fill a few dollars; unconfirmed: a proxy venue, a poor check-in record
            if any(l.get("book") == "polymarket_us" and l.get("avail") is None for l in o.get("legs") or []):
                continue           # Dec 14: a Polymarket price with no size read from its book can hold only cents
            k = "o|" + o["kind"] + "|" + "|".join(l["book"] + l["label"] for l in o["legs"])
            if k in st["sent"]:
                continue
            if o["kind"] == "arb" and o["profit"] < cfg.get("minArb", 0.03):
                continue           # Dec 16: Vince's 3% bar (was 1%); config/alerts.json minArb changes it
            if o["kind"] == "middle" and not o.get("free") and (not cfg.get("middles") or o["ev"] < cfg.get("minMiddle", 0.02)):
                continue           # a no-risk middle always goes out; an EV middle only with cfg middles: true (no graded record yet)
            fresh.append((k, o))
        fresh.sort(key=lambda x: (not x[1].get("free"), -(x[1].get("score") or 0)))
        if fresh:
            lines = []
            for k, o in fresh[:5]:
                head = (f"ARB +{o['profit'] * 100:.1f}%" if o["kind"] == "arb"
                        else f"NO-RISK MIDDLE: +{o['worst'] * 100:.1f}% either way, both win {o['pMiddle'] * 100:.0f}% of the time" if o.get("free")
                        else f"MIDDLE EV +{o['ev'] * 100:.1f}% ({o['pMiddle'] * 100:.0f}% to hit)")
                legs = " | ".join(f"{l['label']} {_am(l['am'])} @ {l['name']} ({s * 100:.0f}%)" for l, s in zip(o["legs"], o["stakes"]))
                size = f"\nfills about ${o['maxStake']:,.0f} in all for ${o['maxProfit']:,.2f}" if o.get("maxStake") is not None else ""
                ver = ""
                try:
                    from zoneinfo import ZoneInfo
                    vt = datetime.fromisoformat(o["verified"]["at"]).astimezone(ZoneInfo("America/Los_Angeles"))
                    ver = f"\n✓ both prices re-checked live at {vt.strftime('%-I:%M:%S %p')} PT"
                except Exception:
                    pass
                try:
                    import oppverify
                    for line in oppverify.age_notes(o.get("legs")):          # Dec 23: "re-checked" is the feed's copy of the
                        ver += "\n" + line                                   # book, which can be minutes old for a sportsbook
                except Exception:
                    pass
                if o.get("why") and not o.get("confirmed", True):
                    ver += "\nMarket moved in the last 45 min: the side that has not followed can go fast. Place the sportsbook leg first."
                lines.append(f"{head} · {o['league']} {o['matchup']}\n{legs}{size}{ver}")
            nf = sum(1 for _, o in fresh[:5] if o.get("free"))
            _post(cfg, f"{nf} no-risk middle{'s' if nf > 1 else ''} open" if nf else f"{len(fresh)} arb/middle{'s' if len(fresh) > 1 else ''} open",
                  "\n\n".join(lines) + "\n\n(% = share of the total stake per leg; exchange prices can move with size)",
                  tags="moneybag", priority=4, click=click + "/#/bet/arbs",          # no-risk middles too: high, not urgent (Dec 22, Vince)
                  actions=arb_actions(fresh[0][1]))
            for k, o in fresh[:5]:
                st["sent"][k] = t
            n += 1
        # strong edges: not during quiet hours
        proof = _proof(data_dir)
        if not _quiet(cfg, now):
            good = []
            for e in edges:
                import policy
                hits = proven(e, proof)
                strong = policy.core(e) and bool(hits)
                if not pregame(e, now) or e.get("live") or e.get("est") or not strong or e.get("supBand") in ("below", "beyond") or e.get("avoid") or (e.get("score") or 0) < cfg.get("minScore", 0.04) \
                        or (e.get("avail") is not None and e["avail"] < THIN) \
                        or (e.get("book") == "polymarket_us" and e.get("avail") is None):   # a few dollars behind it, or size unknown
                    continue
                tr = e.get("track") or {}
                if (tr.get("gap") if tr.get("gap") is not None else tr.get("clv", 0)) < 0:     # that kind of edge loses more than its fair says
                    continue
                k = f"e|{e['gameId']}|{e['label']}|{e['book']}"
                if k in st["sent"]:
                    continue
                good.append((k, e, hits))
            if good:
                body = "\n".join(f"{e['label']} {'pickem' if e.get('pickem') else _am(e.get('am'))} @ {e['bookName']} · edge {e['edge'] * 100:.1f}% · {e['league']}"
                                 + "\n" + _why_line(h, _kind(e))
                                 + (f"\n  {e['why']['t']}" if (e.get('why') or {}).get('k') in ('lag', 'move') else "")
                                 for k, e, h in good[:6])
                import region
                body += ("\n" + region.note()) if region.note() else ""
                _post(cfg, f"{len(good)} new edge{'s' if len(good) > 1 else ''}", body, tags="chart_with_upwards_trend", click=click + "/#/bet/edges",
                      actions=edge_actions([e for _, e, _ in good[:6]]))
                for k, e, h in good[:6]:
                    st["sent"][k] = t
                    _log_sent(data_dir, now, "edge", e, h)
                n += 1
        # sharp move, venue lagging: the sharp books moved toward a side and one of Vince's venues hasn't followed yet.
        # Time-sensitive (minutes), so it gets its own alert, with the reason in plain words
        if not _quiet(cfg, now):
            lag = []
            for e in edges:
                w = e.get("why") or {}
                if w.get("k") != "lag" or not pregame(e, now) or e.get("live") or e.get("muted") or e.get("avoid") or e.get("est") or (e.get("edge") or 0) < cfg.get("lagMinEdge", 0.02) \
                        or (e.get("avail") is not None and e["avail"] < THIN) or (e.get("book") == "polymarket_us" and e.get("avail") is None):
                    continue
                hits = [h for h in proven(e, proof) if h[0] == "venue_lag"]
                if not hits:
                    continue       # Dec 16: "Sharp move, venue lagging" alerts wait until venue_lag is proven on game lines
                k = f"lag|{e['gameId']}|{e['label']}|{e['book']}"
                if k not in st["sent"]:
                    lag.append((k, e))
            if lag:
                body = "\n".join(f"{e['label']} {'pickem' if e.get('pickem') else _am(e.get('am'))} @ {e['bookName']} · edge {e['edge'] * 100:.1f}%\n  {e['why']['t']}" for k, e in lag[:4])
                _post(cfg, f"Sharp move, {lag[0][1]['bookName']}{' and others' if len({e['book'] for _, e in lag}) > 1 else ''} lagging", body,
                      tags="zap", priority=4, click=click + "/#/bet/edges", actions=edge_actions([e for _, e in lag[:4]]))
                for k, e in lag[:4]:
                    st["sent"][k] = t
                    _log_sent(data_dir, now, "lag", e, [("venue_lag",)])
                n += 1
        if graded and cfg.get("results"):
            body = "\n".join(f"{g['result'].upper()} {g['label']} {g.get('profit', '')}" for g in graded[:10])
            _post(cfg, f"{len(graded)} bet{'s' if len(graded) > 1 else ''} graded", body, tags="white_check_mark", click=click + "/#/ledger")
            n += 1
    except Exception as e:
        log(f"alerts: send failed ({type(e).__name__})")
    _save(data_dir, st, now)
    return n


DISC_MIN = 0.05           # a discounted pick'em line is alerted at 5+ points over a pick's break-even


def _stat(mk):
    return (mk or "").replace("player_", "").replace("_", " ").replace("yds", "yards").replace("reception", "receiving")


def promos(found, disc, data_dir, now=None, log=print):
    """phone alerts for what the day brings beyond the board (Dec 18, Vince: "notifs for arbs and edges and promos"): a new
    offer from the email scan (promodesk.found) and a new discounted pick'em line (discounts.find, DISC_MIN+). Each goes
    once, outside quiet hours (one found at night waits for the morning); the first run only notes what is already there.
    Discounted lines have no graded record yet: the alert says to check the payout in the app. Returns alerts sent."""
    cfg = _cfg(data_dir)
    if not cfg or not cfg.get("topic") or cfg.get("promos") is False:
        return 0
    now = now or datetime.now(timezone.utc)
    st = _state(data_dir)
    first = "promoSeen" not in st
    seen, dseen = set(st.get("promoSeen") or []), set(st.get("discSeen") or [])
    offers = [x for x in (found or {}).get("items") or [] if x.get("kind") == "promo" and x.get("id")]
    lines = [(f"{x.get('gameId')}|{x.get('player')}|{x.get('market')}|{x.get('book')}|{x.get('point')}", x)
             for x in disc or [] if (x.get("edge") or 0) >= cfg.get("discMin", DISC_MIN)]
    new_o = [x for x in offers if x["id"] not in seen]
    new_l = [(k, x) for k, x in lines if k not in dseen]
    click = cfg.get("click", "https://slate-ledger.web.app")
    n = 0
    if first:
        new_o, new_l = [], []
        seen |= {x["id"] for x in offers}
        dseen |= {k for k, _ in lines}
    elif not _quiet(cfg, now):
        try:
            if new_o:
                body = "\n".join(f"{x.get('venueName') or x.get('venue')}: {str(x.get('text') or x.get('subject') or '')[:110]}"
                                 + (f" (ends {str(x['expires'])[:10]})" if x.get("expires") else "") for x in new_o[:5])
                _post(cfg, f"{len(new_o)} new promo{'s' if len(new_o) > 1 else ''}", body, tags="gift", click=click + "/#/promos")
                seen |= {x["id"] for x in new_o}
                n += 1
            if new_l:
                body = "\n".join(f"{x['player']} over {x['point']} {_stat(x.get('market'))} at {x.get('bookName') or x['book']} (usual {x.get('std')}): "
                                 f"{x['p'] * 100:.1f}% vs {x['be'] * 100:.1f}% needed" for _, x in new_l[:5])
                pp = next((x["pp"] for _, x in new_l if x.get("book") == "prizepicks" and x.get("pp")), None)
                _post(cfg, f"Discounted line{'s' if len(new_l) > 1 else ''}: check the payout in the app", body, tags="scissors", click=click + "/#/",
                      actions=_acts([("PrizePicks: add the pick", f"https://app.prizepicks.com/?projections={pp}")]) if pp else None)
                dseen |= {k for k, _ in new_l}
                n += 1
        except Exception as e:
            log(f"promo alerts failed: {type(e).__name__}")
    st = _state(data_dir)               # re-read: the board's own alerts may have saved since
    st["promoSeen"], st["discSeen"] = sorted(seen)[-400:], sorted(dseen)[-400:]
    json.dump(st, open(os.path.join(data_dir, "latest", "alerts_state.json"), "w"), separators=(",", ":"))
    return n


def share_topic(db, data_dir):
    """the topic, readable only by the owner's signed-in site (Firestore private/alerts), so the site can show how to
    subscribe and send a test alert. Written only when it changes; the topic never goes to this public repo or the logs."""
    cfg = _cfg(data_dir)
    if not cfg or not cfg.get("topic") or db is None:
        return False
    st = _state(data_dir)
    want = {"topic": cfg["topic"], "quietStart": cfg.get("quietStart", 23), "quietEnd": cfg.get("quietEnd", 7)}
    if st.get("shared") == want:
        return False
    db.document("private/alerts").set(want)
    st["shared"] = want
    json.dump(st, open(os.path.join(data_dir, "latest", "alerts_state.json"), "w"), separators=(",", ":"))
    return True


def share_dispatch(db, data_dir):
    """the site's instant-refresh token (a fine-grained GitHub token that can only run this repo's workflows): kept in the
    repo secret DISPATCH_TOKEN and copied to Firestore private/dispatch (owner-only) when it changes, so renewing it is one
    paste into GitHub. Only a hash prefix is kept in state; the token never reaches the logs or either repo."""
    tok = (os.environ.get("DISPATCH_TOKEN") or "").strip()
    if not tok or db is None:
        return False
    import hashlib
    h = hashlib.sha256(tok.encode()).hexdigest()[:16]
    path = os.path.join(data_dir, "latest", "dispatch_state.json")
    try:
        if json.load(open(path)).get("h") == h:
            return False
    except Exception:
        pass
    db.document("private/dispatch").set({"token": tok}, merge=True)
    json.dump({"h": h}, open(path, "w"))
    return True


def _pt(iso_s):
    from zoneinfo import ZoneInfo
    t = datetime.fromisoformat(str(iso_s).replace("Z", "+00:00")).astimezone(ZoneInfo("America/Los_Angeles"))
    return t.strftime("%I:%M %p").lstrip("0")


def feed(down, events, data_dir, now, log=print):
    """a venue missing from the odds feed (feedwatch): one alert when it goes, one when it is back; held through quiet hours
    and sent after them if it is still out. Only venues that matter to prices: the exchanges and the books with weight."""
    cfg = _cfg(data_dir)
    if not cfg or not cfg.get("topic") or cfg.get("feed") is False:
        return 0
    counts = lambda v: (C.BOOKS.get(v) or {}).get("kind") == "exchange" or ((C.BOOKS.get(v) or {}).get("weight") or 0) > 0
    st = _state(data_dir)
    seen = st.setdefault("feedSeen", {})
    click, n = cfg.get("click", "https://slate-ledger.web.app"), 0
    try:
        for kind, e in events:
            if kind == "back" and seen.pop(e["venue"], None) and not _quiet(cfg, now):
                _post(cfg, f"{e['name']} is back on the odds feed", f"It was missing from {_pt(e['since'])} to {_pt(e.get('back') or now.isoformat())} PT.",
                      tags="white_check_mark", priority=2, click=click)
                n += 1
        for e in down:
            if not counts(e["venue"]) or seen.get(e["venue"]) == e["since"] or _quiet(cfg, now):
                continue
            _post(cfg, f"{e['name']} dropped out of the odds feed",
                  f"No {e['name']} prices on {', '.join(e['leagues'])} since {_pt(e['since'])} PT. Its lines are missing from edges and arbs until the feed has it again.",
                  tags="warning", priority=3, click=click)
            seen[e["venue"]] = e["since"]
            n += 1
    except Exception as ex:
        log(f"feed alert failed: {type(ex).__name__}")
    _save(data_dir, st, now)
    return n


def arb_digest(data_dir, now, log=print):
    """one message a morning (after quiet hours, once a Pacific day): yesterday's arbs at the arb bar, by venue pair, time first
    seen, lead time, how long they lasted and what they took (oppreport.day_digest); cfg digest: false turns it off"""
    cfg = _cfg(data_dir)
    if not cfg or not cfg.get("topic") or cfg.get("digest") is False or _quiet(cfg, now):
        return 0
    from zoneinfo import ZoneInfo
    import oppreport
    pt = now.astimezone(ZoneInfo("America/Los_Angeles"))
    st = _state(data_dir)
    if st.get("digestDay") == pt.strftime("%Y-%m-%d"):
        return 0
    yday = pt - timedelta(days=1)
    bar, n = cfg.get("minArb", 0.03), 0
    try:
        dg = oppreport.day_digest(oppreport._jsonl(os.path.join(data_dir, "track", "arbs", yday.strftime("%Y-%m-%d") + ".jsonl")), bar)
        import arbscan
        ms = arbscan.day_summary(oppreport._jsonl(os.path.join(data_dir, "track", "arbscan", yday.strftime("%Y-%m-%d") + ".jsonl")), bar)
        if dg["seen"] or ms["seen"]:
            _post(cfg, f"Arbs yesterday: {dg['n']} held up at {bar * 100:.0f}%+ ({yday.strftime('%a %b')} {yday.day})", "\n".join(dg["lines"] + ms["lines"]),
                  tags="bar_chart", priority=2, click=cfg.get("click", "https://slate-ledger.web.app") + "/#/bet/arbs")
            n = 1
        st["digestDay"] = pt.strftime("%Y-%m-%d")
    except Exception as ex:
        log(f"arb digest failed: {type(ex).__name__}")
    _save(data_dir, st, now)
    return n


def steam(data_dir, now, items, log=print):
    """phone alert for each new steam item (a sharp move with a venue still at the old price): sent at once, any hour,
    because the window is minutes; cfg steamMinEdge (default 2%) sets the bar"""
    cfg = _cfg(data_dir)
    if not cfg or not cfg.get("topic") or cfg.get("steam") is False:
        return 0
    st = _state(data_dir)
    n = 0
    # Dec 16: the scanner only watches main game lines; its alerts wait until "Steam: fair just moved toward it" is proven on game
    # lines (props +5.8% t 2.6, game lines +1% t 0.05 on the first read)
    if not _cell_ok(((_proof(data_dir).get("steam_follow") or {}).get("byKind") or {}).get("line")):
        return 0
    try:
        for i in sorted(items, key=lambda x: -x["edge"]):
            k = "s|" + i["id"]
            if k in st["sent"] or i["edge"] < cfg.get("steamMinEdge", 0.02):
                continue
            title = f"Sharp move: {i['venueName']} lagging ({i['league']})"
            body = (f"{i['text']} ({100 * i['edge']:.1f}% edge vs the new fair {100 * i['fair']:.0f}%). "
                    f"{i['matchup']}. Grab it before {i['venueName']} adjusts.")
            _post(cfg, title, body, tags="zap", priority=5, click=cfg.get("click", "https://slate-ledger.web.app") + "/#/bet/edges")
            st["sent"][k] = now.isoformat()
            n += 1
        if n:
            _save(data_dir, st, now)
    except Exception as e:
        log(f"alerts: steam failed ({type(e).__name__})")
    return n


KEY_ALERT_EVERY_H = 6


def key_rejected(data_dir, now, code, detail="", log=print):
    """phone alert when The Odds API rejects the key (401: deactivated, e.g. a failed payment, or invalid). Dec 3 audit:
    the key was deactivated at ~3:45 PM PT Dec 1 and every auto run failed for 33+ hours (no pulls, edges or closes) with
    nothing reaching Vince. Sent any hour, at most every KEY_ALERT_EVERY_H hours; the key itself never appears."""
    cfg = _cfg(data_dir)
    if not cfg or not cfg.get("topic"):
        return 0
    st = _state(data_dir)
    k = "key|odds"
    last = st["sent"].get(k)
    try:
        if last and (now - datetime.fromisoformat(last)).total_seconds() < KEY_ALERT_EVERY_H * 3600:
            return 0
    except ValueError:
        pass
    why = "deactivated (cancelled or a failed payment)" if "DEACTIVATED" in str(detail).upper() else f"rejected ({code})"
    body = (f"The Odds API key was {why}. Every odds pull is failing: no lines, edges, arbs or closes until it is fixed. "
            "Check the payment at the-odds-api.com; a new key goes in the ODDS_API_KEY GitHub secret.")
    try:
        _post(cfg, "Odds API key not working", body, tags="warning", priority=5, click=cfg.get("click"))
        st["sent"][k] = now.isoformat()
        _save(data_dir, st, now)
        log("alerts: sent the odds key alert")
        return 1
    except Exception as e:
        log(f"alerts: key alert failed ({type(e).__name__})")
        return 0
