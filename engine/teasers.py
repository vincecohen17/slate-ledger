"""NFL teaser legs priced off the sharp alternate-spread ladder (Dec 16).

A teaser moves each spread 6 (6.5, 7) points your way and pays a fixed price for the pair. Its worth is all in which
numbers the move crosses: NFL margins pile up on 3 and 7, so a leg that crosses both (a favorite of 7.5-8.5 teased under
3, an underdog of 1.5-2.5 teased past 7: the "Wong" legs) gains far more than six ordinary points. Books price every
teaser the same, so the question for each leg is simply: what is its chance at the teased number, and is that above the
break-even of the price on offer? A two-team teaser at decimal D needs each leg at sqrt(1 / D): 72.4% at -110,
73.9% at -120, 75.2% at -130, 75.8% at -135.

The chance comes from the board's own sharp fair on the alternate spread at the teased number (the exact row, else a
straight line between its neighbours within a point). Nothing of ours is in it. The feed carries no teaser prices, so the
board shows each leg's chance and the break-even at each common price; the price the book shows decides.

Paper record: every leg at 73.9%+ (worth taking at -120) inside 24 h is logged once (track/teasers/open.json) and graded
from the final score at its teased number into track/methods/graded.jsonl (m "teaser_leg", priced as one leg of a -120
pair: 1.354). Methods board key teaser_leg, paper only.
"""
import json
import os
from datetime import datetime, timedelta

TEASE = (6.0, 6.5, 7.0)
PRICES = {"-110": 1.9091, "-120": 1.8333, "-130": 1.7692, "-135": 1.7407}
PAPER_PRICE = "-120"
PAPER_DEC = round(PRICES[PAPER_PRICE] ** 0.5, 4)        # one leg of a two-team teaser at -120
PAPER_MIN = round(1 / PAPER_DEC, 4)                     # 0.7385
PAPER_AHEAD_H = 24
LEAGUES = ("NFL",)
MIN_FW = 1.5            # the teased number needs a real sharp quote behind it (one sharp book or better)


def _iso(t):
    return datetime.fromisoformat(str(t).replace("Z", "+00:00"))


def need(dec, n=2):
    """chance each leg needs for an n-team teaser at decimal price dec"""
    return (1 / dec) ** (1 / n)


def ladder(doc):
    """{home spread: (sharp fair the home side covers it, fairWeight)} from the main and alternate full-game spreads"""
    out = {}
    home = doc.get("home")
    for l in doc.get("lines") or []:
        if l.get("market") not in ("spreads", "alternate_spreads") or l.get("point") is None:
            continue
        f = (l.get("fair") or {}).get(home)
        if f is None or l.get("fairSource") != "sharp" or len(l.get("outcomes") or []) != 2:
            continue
        fw = l.get("fairWeight") or 0
        if l["point"] not in out or fw > out[l["point"]][1]:
            out[l["point"]] = (f, fw)
    return out


def p_home(lad, x):
    """(chance the home side covers a spread of x, fairWeight behind it, exact row?) or None"""
    if x in lad and lad[x][1] >= MIN_FW:
        return lad[x][0], lad[x][1], True
    lo = max((k for k in lad if k < x and x - k <= 1.0 and lad[k][1] >= MIN_FW), default=None)
    hi = min((k for k in lad if k > x and k - x <= 1.0 and lad[k][1] >= MIN_FW), default=None)
    if lo is None or hi is None:
        return None
    w = (x - lo) / (hi - lo)
    return lad[lo][0] * (1 - w) + lad[hi][0] * w, min(lad[lo][1], lad[hi][1]), False


def wong(line):
    """the two windows whose six points cross both 3 and 7"""
    return -8.5 <= line <= -7.5 or 1.5 <= line <= 2.5


def legs(game_docs, now):
    out = []
    for d in game_docs:
        if d.get("league") not in LEAGUES or not d.get("commence"):
            continue
        hrs = (_iso(d["commence"]) - now).total_seconds() / 3600
        if hrs <= 0:
            continue
        main = next((l for l in d.get("lines") or [] if l.get("market") == "spreads" and l.get("isMain") and l.get("point") is not None), None)
        if not main:
            continue
        lad, h = ladder(d), main["point"]
        for team, line, is_home in ((d["home"], h, True), (d["away"], -h, False)):
            tz = {}
            for t in TEASE:
                r = p_home(lad, h + t) if is_home else p_home(lad, h - t)
                if not r:
                    continue
                p = r[0] if is_home else 1 - r[0]
                tz[str(t)] = {"pt": line + t, "p": round(p, 4), "fw": r[1], "exact": r[2]}
            if not tz:
                continue
            out.append({"gameId": d["id"], "league": d["league"], "matchup": f"{d['away']} @ {d['home']}", "commence": d["commence"],
                        "hrs": round(hrs, 1), "team": team, "home": is_home, "line": line, "wong": wong(line), "t": tz})
    out.sort(key=lambda x: -((x["t"].get("6.0") or {}).get("p") or 0))
    return out


def pairs(lg, top=6):
    """the best two-team 6-point teasers across different games, with the return at each common price"""
    six = [x for x in lg if "6.0" in x["t"]]
    best, used = [], {}
    for i, a in enumerate(six):
        for b in six[i + 1:]:
            if a["gameId"] == b["gameId"]:
                continue
            p = a["t"]["6.0"]["p"] * b["t"]["6.0"]["p"]
            best.append({"legs": [{"team": x["team"], "line": x["line"], "pt": x["t"]["6.0"]["pt"], "p": x["t"]["6.0"]["p"], "wong": x["wong"],
                                   "gameId": x["gameId"], "matchup": x["matchup"], "commence": x["commence"]} for x in (a, b)],
                         "p": round(p, 4), "needDec": round(1 / p, 4), "ev": {k: round(p * v - 1, 4) for k, v in PRICES.items()}})
    best.sort(key=lambda x: -x["p"])
    out = []
    for x in best:              # each leg in at most two listed pairs, so the list isn't one leg six times
        ks = [(l["gameId"], l["team"]) for l in x["legs"]]
        if any(used.get(k, 0) >= 2 for k in ks):
            continue
        for k in ks:
            used[k] = used.get(k, 0) + 1
        out.append(x)
        if len(out) >= top:
            break
    return out


def _score(fin):
    try:
        return float(fin["home"]["score"]), float(fin["away"]["score"])
    except Exception:
        return None


def track(data_dir, lg, fin_by_gid, now, log=print):
    """paper-log legs worth taking at -120 and grade the ones whose games are final; returns rows graded"""
    fn = os.path.join(data_dir, "track", "teasers", "open.json")
    os.makedirs(os.path.dirname(fn), exist_ok=True)
    try:
        op = json.load(open(fn))
    except Exception:
        op = {}
    for x in lg:
        six = x["t"].get("6.0")
        k = f"{x['gameId']}|{'H' if x['home'] else 'A'}"
        if not six or k in op or x["hrs"] > PAPER_AHEAD_H or six["p"] < PAPER_MIN:
            continue
        op[k] = {"gameId": x["gameId"], "league": x["league"], "matchup": x["matchup"], "commence": x["commence"], "team": x["team"],
                 "home": x["home"], "line": x["line"], "pt": six["pt"], "fair": six["p"], "wong": x["wong"], "exact": six["exact"],
                 "at": now.isoformat()}
    rows = []
    for k, e in list(op.items()):
        fin = fin_by_gid.get(e["gameId"])
        sc = _score(fin) if fin else None
        if sc is None:
            if now - _iso(e["commence"]) > timedelta(days=5):
                op.pop(k)
            continue
        margin = (sc[0] - sc[1]) if e["home"] else (sc[1] - sc[0])
        v = margin + e["pt"]
        y = None if v == 0 else 1.0 if v > 0 else 0.0          # a push leaves the teaser a straight bet: no result here
        rows.append({"d": e["commence"][:10], "m": "teaser_leg", "gid": e["gameId"], "sport": "americanfootball_nfl", "league": e["league"],
                     "mk": "teaser6", "kind": "line", "side": e["team"], "pt": e["pt"], "line": e["line"], "wong": e["wong"],
                     "dec": PAPER_DEC, "fair": e["fair"], "y": y, "pnl": None if y is None else round(y * PAPER_DEC - 1, 4)})
        op.pop(k)
    json.dump(op, open(fn, "w"), separators=(",", ":"))
    if rows:
        gfn = os.path.join(data_dir, "track", "methods", "graded.jsonl")
        os.makedirs(os.path.dirname(gfn), exist_ok=True)
        with open(gfn, "a") as f:
            for r in rows:
                f.write(json.dumps(r, separators=(",", ":")) + "\n")
        log(f"teasers: {len(rows)} paper legs graded")
    return len(rows)


def run(data_dir, game_docs, fin_by_gid, now, log=print):
    lg = legs(game_docs, now)
    n = track(data_dir, lg, fin_by_gid or {}, now, log=log)
    board = {"updated": now.isoformat(), "prices": PRICES, "need": {k: round(need(v), 4) for k, v in PRICES.items()},
             "paperPrice": PAPER_PRICE, "legs": lg[:40], "pairs": pairs(lg), "nGraded": n}
    return board
