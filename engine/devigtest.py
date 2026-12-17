"""Which de-vig is right for game lines? (Dec 16, mode devigtest -> stats/devigtest.json)

Our fair takes each book's two prices, splits its margin in proportion (p / sum), and averages the books by weight. On
lopsided lines that leaves the longshot too high (fairadj's slope: 1.08 over 169k rows). This replays every finished
game's last pull before the start and rebuilds each full-game line's consensus four ways from the same quotes and weights:

  prop   p / sum                      (what build._consensus does)
  add    p - margin / 2               (equal margin a side)
  power  p ^ k with sum p ^ k = 1     (longshots give up more)
  shin   Shin's insider model         (between prop and power)

and scores each against the result (log loss on the tracked side, paired with prop, standard errors clustered by game).
No parameter is fitted, so there is nothing to walk forward: the comparison is out of sample by construction.
Reported for all lines, lopsided ones (fair outside 30-70%), by market and by sport. A method is worth shipping only at
t >= 2 on all lines without losing on the near-even ones.
"""
import glob
import json
import math
import os
from datetime import datetime, timezone

import build as B
import closemkt
import config as C

MAX_AGE_MIN = 120           # the pull must be within two hours of the start
BASES = ("h2h", "spreads", "totals", "team_totals")


def _power(pi):
    lo, hi = 1.0, 8.0
    for _ in range(50):
        k = (lo + hi) / 2
        if sum(p ** k for p in pi) > 1:
            lo = k
        else:
            hi = k
    return [p ** k for p in pi]


def _shin(pi):
    s = sum(pi)

    def at(z):
        return [(math.sqrt(z * z + 4 * (1 - z) * p * p / s) - z) / (2 * (1 - z)) for p in pi]
    lo, hi = 0.0, 0.4
    for _ in range(50):
        z = (lo + hi) / 2
        if sum(at(z)) > 1:
            lo = z
        else:
            hi = z
    return at(z)


def devig(pi, how):
    s = sum(pi)
    if how == "prop" or s <= 1.0005:        # an exchange's two asks can sum to 1 or less: nothing to remove
        return [p / s for p in pi]
    if how == "add":
        out = [p - (s - 1) / len(pi) for p in pi]
        if min(out) <= 0.002:
            return [p / s for p in pi]
        return out
    out = _power(pi) if how == "power" else _shin(pi)
    t = sum(out)
    return [p / t for p in out]


METHODS = ("prop", "add", "power", "shin")


def fairs(line):
    """{method: chance of outcomes[0]} from the line's own quotes and weights, or None"""
    outs = line.get("outcomes") or []
    qs = [q for q in line.get("quotes") or [] if q.get("nv") and q.get("vig") is not None and all(o in q["nv"] for o in outs)]
    if len(outs) != 2 or len(qs) < 2:
        return None
    wq = [(q.get("w") or 0, q) for q in qs]
    if not any(w > 0 for w, _ in wq):
        wq = [(1.0, q) for q in qs]
    res = {}
    for how in METHODS:
        acc = wsum = 0.0
        for w, q in wq:
            if w <= 0:
                continue
            pi = [q["nv"][o] * (1 + q["vig"]) for o in outs]
            acc += w * devig(pi, how)[0]
            wsum += w
        res[how] = acc / wsum
    return res


def _y(line, home, hs, as_):
    """result for outcomes[0], None on a push or a line that can't be graded from the final score"""
    mk = (line.get("market") or "").replace("alternate_", "")
    o0, pt = line["outcomes"][0], line.get("point")
    if mk == "h2h":
        if hs == as_:
            return None
        return float((hs > as_) == (o0 == home))
    if pt is None:
        return None
    if mk == "spreads":
        v = hs - as_ + pt
        return None if v == 0 else float((v > 0) == (o0 == home))
    if mk == "totals":
        v = hs + as_ - pt
        return None if v == 0 else float((v > 0) == (o0 == "Over"))
    if mk == "team_totals":
        team = line.get("team")
        if not team:
            return None
        sc = hs if team == home else as_
        v = sc - pt
        return None if v == 0 else float((v > 0) == (o0 == "Over"))
    return None


def _cl(rows, how):
    """mean log-loss gain of a method over prop in mnats, SE clustered by game"""
    g = {}
    for r in rows:
        a = g.setdefault(r["gid"], [0.0, 0])
        a[0] += r["ll"]["prop"] - r["ll"][how]
        a[1] += 1
    n, G = sum(a[1] for a in g.values()), len(g)
    if G < 6:
        return {"n": n, "games": G}
    m = sum(a[0] for a in g.values()) / n
    ss = sum((a[0] - m * a[1]) ** 2 for a in g.values())
    se = math.sqrt(ss * G / (G - 1)) / n
    return {"n": n, "games": G, "gain": round(m * 1000, 3), "se": round(se * 1000, 3), "t": round(m / se, 2) if se > 0 else None}


def run(data_dir, log=print):
    B.FAIR_SHIFT, B.FAIR_SLOPE = {}, {}
    rows, n_games, n_nopull = [], 0, 0
    for fn in sorted(glob.glob(os.path.join(data_dir, "finals", "*.json"))):
        try:
            F = json.load(open(fn))
        except Exception:
            continue
        for fin in (F.values() if isinstance(F, dict) else F):
            if not isinstance(fin, dict) or not isinstance(fin.get("home"), dict):
                continue
            gid, sport = fin.get("gameId"), fin.get("sport")
            try:
                hs, as_ = float(fin["home"]["score"]), float(fin["away"]["score"])
            except Exception:
                continue
            if not gid or not sport or not fin.get("commence"):
                continue
            ev = None
            start = datetime.fromisoformat(fin["commence"].replace("Z", "+00:00"))
            for kind in ("event", "lines"):
                for t, pf in closemkt._pulls(data_dir, sport, gid, fin["commence"], kind)[:1]:
                    if (start - t).total_seconds() > MAX_AGE_MIN * 60:
                        continue
                    e = closemkt._event(closemkt._load(pf), gid)
                    if e and e.get("bookmakers"):
                        ev = e
                if ev:
                    break
            if not ev:
                n_nopull += 1
                continue
            try:
                g = B.build_game(ev, C.label(sport))
                g.setdefault("lines", [])
                try:
                    B.add_extra_lines(ev, g)
                except Exception:
                    pass
            except Exception:
                continue
            closemkt._LOADED.clear()
            n_games += 1
            home = ev["home_team"]
            for l in g["lines"]:
                mk = l.get("market") or ""
                base = mk.replace("alternate_", "")
                if base not in BASES or l.get("modelFair") or l.get("oneSided"):
                    continue
                f = fairs(l)
                y = _y(l, home, hs, as_) if f else None
                if y is None:
                    continue
                ll = {}
                for how, p in f.items():
                    p = min(1 - 1e-4, max(1e-4, p))
                    ll[how] = -math.log(p if y == 1 else 1 - p)
                rows.append({"gid": gid, "sport": sport, "mk": base, "alt": mk != base, "f": f["prop"], "ll": ll,
                             "soft": not any((q.get("w") or 0) >= 3 for q in l.get("quotes") or [])})
    out = {"updated": datetime.now(timezone.utc).isoformat(), "games": n_games, "noPull": n_nopull, "rows": len(rows), "cuts": {}}
    cuts = {"all": lambda r: True, "lopsided": lambda r: r["f"] < 0.3 or r["f"] > 0.7, "near": lambda r: 0.3 <= r["f"] <= 0.7,
            "far": lambda r: r["f"] < 0.15 or r["f"] > 0.85, "main": lambda r: not r["alt"], "alt": lambda r: r["alt"],
            "noSharp": lambda r: r["soft"], "withSharp": lambda r: not r["soft"]}
    for b in BASES:
        cuts["mk:" + b] = (lambda r, b=b: r["mk"] == b)
    for s in sorted({r["sport"] for r in rows}):
        cuts["sport:" + s] = (lambda r, s=s: r["sport"] == s)
    for name, f in cuts.items():
        sub = [r for r in rows if f(r)]
        if sub:
            out["cuts"][name] = {how: _cl(sub, how) for how in METHODS if how != "prop"}
    os.makedirs(os.path.join(data_dir, "stats"), exist_ok=True)
    json.dump(out, open(os.path.join(data_dir, "stats", "devigtest.json"), "w"), indent=1)
    log(f"devigtest: {len(rows)} lines over {n_games} games ({n_nopull} with no pull inside {MAX_AGE_MIN} min)")
    for name in ("all", "lopsided", "near", "far", "noSharp"):
        c = out["cuts"].get(name) or {}
        log(f"devigtest {name}: " + ", ".join(f"{how} {v.get('gain')} mnats t {v.get('t')}" for how, v in c.items()))
    return out
