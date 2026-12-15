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


def _post(cfg, title, body, tags="", priority=3, click=None):
    req = urllib.request.Request(f"https://ntfy.sh/{cfg['topic']}", data=body.encode("utf-8"), method="POST",
                                 headers={"Title": title.encode("ascii", "ignore").decode(), "Tags": tags, "Priority": str(priority),
                                          **({"Click": click} if click else {})})
    urllib.request.urlopen(req, timeout=10).read()


def _quiet(cfg, now):
    from zoneinfo import ZoneInfo
    h = now.astimezone(ZoneInfo("America/Los_Angeles")).hour       # Pacific, standard and daylight time
    a, b = cfg.get("quietStart", 23), cfg.get("quietEnd", 7)
    return (h >= a or h < b) if a > b else (a <= h < b)


def _am(x):
    return "" if x is None else (f"+{x}" if x > 0 else str(x))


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
            if o.get("suspect") or o.get("thin") or not o.get("confirmed", True):
                continue           # thin: the exchanges only fill a few dollars; unconfirmed: one pull, a proxy venue or an old price
            if not (o.get("verified") or {}).get("ok"):
                continue           # Nov 29: only opps re-pulled live from both venues this run (oppverify.py) go out
            if any(l.get("book") == "polymarket_us" and l.get("avail") is None for l in o.get("legs") or []):
                continue           # Dec 14: a Polymarket price with no size read from its book can hold only cents
            k = "o|" + o["kind"] + "|" + "|".join(l["book"] + l["label"] for l in o["legs"])
            if k in st["sent"]:
                continue
            if o["kind"] == "arb" and o["profit"] < cfg.get("minArb", 0.01):
                continue
            if o["kind"] == "middle" and not o.get("free") and o["ev"] < cfg.get("minMiddle", 0.02):
                continue           # a no-risk middle always goes out, whatever its EV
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
                lines.append(f"{head} · {o['league']} {o['matchup']}\n{legs}{size}{ver}")
            nf = sum(1 for _, o in fresh[:5] if o.get("free"))
            _post(cfg, f"{nf} no-risk middle{'s' if nf > 1 else ''} open" if nf else f"{len(fresh)} arb/middle{'s' if len(fresh) > 1 else ''} open",
                  "\n\n".join(lines) + "\n\n(% = share of the total stake per leg; exchange prices can move with size)",
                  tags="rotating_light,moneybag" if nf else "moneybag", priority=5 if nf else 4, click=click + "/#/edges")
            for k, o in fresh[:5]:
                st["sent"][k] = t
            n += 1
        # strong edges: not during quiet hours
        if not _quiet(cfg, now):
            good = []
            for e in edges:
                import policy
                strong = policy.core(e) and (e.get("pickem") or (e.get("edge") or 0) >= policy.CORE or policy.backed(e)) \
                    and (not e.get("player") or e.get("logic") == "agrees")       # game lines: no model vote (policy.py)
                if e.get("live") or e.get("est") or not strong or e.get("supBand") in ("below", "beyond") or e.get("avoid") or (e.get("score") or 0) < cfg.get("minScore", 0.04) \
                        or (e.get("avail") is not None and e["avail"] < THIN) \
                        or (e.get("book") == "polymarket_us" and e.get("avail") is None):   # a few dollars behind it, or size unknown
                    continue
                tr = e.get("track") or {}
                if (tr.get("gap") if tr.get("gap") is not None else tr.get("clv", 0)) < 0:     # that kind of edge loses more than its fair says
                    continue
                k = f"e|{e['gameId']}|{e['label']}|{e['book']}"
                if k in st["sent"]:
                    continue
                good.append((k, e))
            if good:
                body = "\n".join(f"{e['label']} {'pickem' if e.get('pickem') else _am(e.get('am'))} @ {e['bookName']} · edge {e['edge'] * 100:.1f}% · {e['league']}"
                                 + (f"\n  {e['why']['t']}" if (e.get('why') or {}).get('k') in ('lag', 'move') else "")
                                 for k, e in good[:6])
                _post(cfg, f"{len(good)} new edge{'s' if len(good) > 1 else ''}", body, tags="chart_with_upwards_trend", click=click + "/#/edges")
                for k, e in good[:6]:
                    st["sent"][k] = t
                n += 1
        # sharp move, venue lagging: the sharp books moved toward a side and one of Vince's venues hasn't followed yet.
        # Time-sensitive (minutes), so it gets its own alert, with the reason in plain words
        if not _quiet(cfg, now):
            lag = []
            for e in edges:
                w = e.get("why") or {}
                if w.get("k") != "lag" or e.get("live") or e.get("muted") or e.get("avoid") or e.get("est") or (e.get("edge") or 0) < cfg.get("lagMinEdge", 0.02) \
                        or (e.get("avail") is not None and e["avail"] < THIN) or (e.get("book") == "polymarket_us" and e.get("avail") is None):
                    continue
                k = f"lag|{e['gameId']}|{e['label']}|{e['book']}"
                if k not in st["sent"]:
                    lag.append((k, e))
            if lag:
                body = "\n".join(f"{e['label']} {'pickem' if e.get('pickem') else _am(e.get('am'))} @ {e['bookName']} · edge {e['edge'] * 100:.1f}%\n  {e['why']['t']}" for k, e in lag[:4])
                _post(cfg, f"Sharp move, {lag[0][1]['bookName']}{' and others' if len({e['book'] for _, e in lag}) > 1 else ''} lagging", body,
                      tags="zap", priority=4, click=click + "/#/edges")
                for k, e in lag[:4]:
                    st["sent"][k] = t
                n += 1
        if graded and cfg.get("results"):
            body = "\n".join(f"{g['result'].upper()} {g['label']} {g.get('profit', '')}" for g in graded[:10])
            _post(cfg, f"{len(graded)} bet{'s' if len(graded) > 1 else ''} graded", body, tags="white_check_mark", click=click + "/#/ledger")
            n += 1
    except Exception as e:
        log(f"alerts: send failed ({type(e).__name__})")
    _save(data_dir, st, now)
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


def steam(data_dir, now, items, log=print):
    """phone alert for each new steam item (a sharp move with a venue still at the old price): sent at once, any hour,
    because the window is minutes; cfg steamMinEdge (default 2%) sets the bar"""
    cfg = _cfg(data_dir)
    if not cfg or not cfg.get("topic") or cfg.get("steam") is False:
        return 0
    st = _state(data_dir)
    n = 0
    try:
        for i in sorted(items, key=lambda x: -x["edge"]):
            k = "s|" + i["id"]
            if k in st["sent"] or i["edge"] < cfg.get("steamMinEdge", 0.02):
                continue
            title = f"Sharp move: {i['venueName']} lagging ({i['league']})"
            body = (f"{i['text']} ({100 * i['edge']:.1f}% edge vs the new fair {100 * i['fair']:.0f}%). "
                    f"{i['matchup']}. Grab it before {i['venueName']} adjusts.")
            _post(cfg, title, body, tags="zap", priority=5, click=cfg.get("click", "https://slate-ledger.web.app") + "/#/edges")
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
