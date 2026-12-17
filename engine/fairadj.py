"""Self-correcting sharp fair (calib/fairadj.json, applied in build._finish_line).

Our no-vig fair splits each book's margin evenly between the two sides. The graded record says that isn't how books
charge: NBA prop overs won about 1.1 points less than their closing fair over the whole 2025-26 backtest (every month
negative, 89k main lines) and 2.6 points less on the live record. So the fair gets a shift on the logit scale for the
side the tracker grades (Over / Yes / home), fit per sport|kind and per market (shrunk toward the sport|kind), weighting
recent days most (half-life HALF_LIFE days; backtest rows count a little, as a stable prior).

It only goes live where it has earned it: a walk-forward test on the live record (each day's shift fit only on earlier
days, scored on that day by log loss against the raw fair, standard error clustered by game) must show a gain 2+ SE
above zero for that sport|kind. Refit and re-tested every time graded rows change, so it keeps up with the market.
"""
import datetime as dt
import glob
import gzip
import json
import math
import os
from collections import defaultdict

HALF_LIFE, BT_W, ALT_W = 14.0, 0.15, 0.4
LAM = (400.0, 800.0)          # shrink (in units of Fisher information) for the sport|kind level and the market level
GATE_T, MIN_SHIFTED = 2.0, 200
# Nov 24 2026 lab: a single market can earn its shift on its own when its sport|kind can't (NBA double-doubles: the de-vigged
# Yes fair ran 15.2% vs 12.3% hit, walk-forward gain t 3.5 while NBA props as a whole sat at t 1.3). One sport|kind gate is one
# test; the market gate scans every market, so its bar is Bonferroni over ~55 market groups (one-sided 0.05 -> t 3.3), with
# 100+ games behind it. Re-tested on every refit like the sport gate, so a market that stops earning it turns itself off.
MARKET_T, MARKET_MIN_CLUS = 3.3, 100


# Dec 16 2026 (game-lines study): favourite-longshot slope for game-line ladders. Splitting each book's margin evenly between
# the two sides (what our de-vig does) leaves the longshot side of a lopsided line too high: books load their margin on the
# longshot (Shin 1993; Strumbelj 2014; the "power" de-vig of Clarke et al. 2017). On 169k graded spread / total / team-total
# rows (alternates included) the tracked side's fair under 10% hit 1.5-3.6 points less than it said and over 90% hit 1-3 points
# more, in every sport; a logistic fit y ~ sigmoid(b x logit(f)) gives b about 1.08 (1.02-1.19 in all 12 sport x market
# groups), and flagged alt-line "edges" on sides under 10% returned -42% (t -3.3, 339 games) against a flagged EV of +31%.
# So the fair for those markets is stretched away from 50%: logit(p') = b x logit(p), one pooled b for every sport, refit on
# every run. It is symmetric (both sides move consistently) and leaves a 50/50 main number alone. Like the shifts, it only
# goes live when its walk-forward test (b fit on earlier days only, scored by log loss against the raw fair, SE clustered by
# game) shows a gain 2+ SE above zero. Moneylines are left out (main numbers priced by the sharp books; 950 rows, no gain).
SLOPE_BIN, SLOPE_MIN_DAYS, SLOPE_MIN_ROWS = 0.05, 10, 5000


def slope_group(g):
    try:
        _sp, kind, mk = g.split("|")
    except ValueError:
        return False
    return kind == "line" and ("spreads" in mk or "totals" in mk)


def _slope_fit(bins):
    """b of y ~ sigmoid(b x), x = logit(raw fair), from {x bin: [n, sum y]} (Newton steps on the binned likelihood)"""
    b = 1.0
    for _ in range(40):
        g1 = h = 0.0
        for x, (n, sy) in bins.items():
            p = _sg(b * x)
            g1 += (sy - n * p) * x
            h += n * p * (1 - p) * x * x
        if h <= 0:
            break
        step = g1 / h
        b += step
        if abs(step) < 1e-7:
            break
    return b


def slope_eval(live):
    rows = [r for r in live if slope_group(r.get("g") or "") and r.get("y") in (0, 1) and 0.005 < r["f"] < 0.995]
    by = defaultdict(list)
    for r in rows:
        by[r["d"]].append(r)
    cum = defaultdict(lambda: [0, 0.0])
    vals, cl, ntrain = [], [], 0
    for i, d in enumerate(sorted(by)):
        if i >= SLOPE_MIN_DAYS and ntrain >= SLOPE_MIN_ROWS:
            b = _slope_fit(cum)
            for r in by[d]:
                vals.append(_ll(r["f"], r["y"]) - _ll(_sg(b * _lg(r["f"])), r["y"]))
                cl.append(r.get("gid") or r["d"])
        for r in by[d]:
            c = cum[round(_lg(r["f"]) / SLOPE_BIN) * SLOPE_BIN]
            c[0] += 1
            c[1] += r["y"]
            ntrain += 1
    if ntrain < SLOPE_MIN_ROWS:
        return None
    b = _slope_fit(cum)
    m, se = _cluster_t(vals, cl)
    t = None if not se else m / se
    return {"n": len(vals), "clusters": len(set(cl)), "rows": ntrain, "b": round(b, 4), "gain": None if m is None else round(m, 6),
            "se": None if not se else round(se, 6), "t": None if t is None else round(t, 2),
            "on": bool(t is not None and t >= GATE_T and m > 0 and 1.0 < b < 1.5)}


def _lg(p):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def _sg(x):
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, x))))


def _top(g):
    sp, kind, _ = g.split("|")
    return f"{sp}|{kind}|*"


def _load(data_dir):
    live, bt = [], []
    for fn in glob.glob(os.path.join(data_dir, "track", "graded", "*.jsonl*")):
        isbt = os.path.basename(fn).startswith("bt_")
        fh = gzip.open(fn, "rt") if fn.endswith(".gz") else open(fn)
        for line in fh:
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("f") is None or r.get("y") is None:
                continue
            (bt if isbt else live).append(r)
    return live, bt


def _bt_sums(bt):
    """backtest rows as fixed prior sums per group (first-order at shift 0)"""
    S = defaultdict(lambda: [0.0, 0.0])
    for r in bt:
        w = BT_W * (ALT_W if r.get("main") is False else 1.0)
        f = r["f"]
        for k in (_top(r["g"]), r["g"]):
            S[k][0] += w * (r["y"] - f)
            S[k][1] += w * f * (1 - f)
    return S


def fit(live, btS, asof):
    """shifts {group: s} as of the start of day `asof` (rows from earlier days only)"""
    t0 = dt.date.fromisoformat(asof)
    rows = []
    for r in live:
        age = (t0 - dt.date.fromisoformat(r["d"])).days
        if age <= 0:
            continue
        rows.append((r, 0.5 ** (age / HALF_LIFE) * (ALT_W if r.get("main") is False else 1.0)))
    out = {}
    for lvl, lam in ((0, LAM[0]), (1, LAM[1])):
        S = defaultdict(lambda: [0.0, 0.0])
        for r, w in rows:
            k = _top(r["g"]) if lvl == 0 else r["g"]
            base = out.get(_top(r["g"]), 0.0) if lvl == 1 else 0.0
            p = _sg(_lg(r["f"]) + base)
            S[k][0] += w * (r["y"] - p)
            S[k][1] += w * p * (1 - p)
        for k in set(S) | {k for k in btS if (k.endswith("|*") if lvl == 0 else not k.endswith("|*"))}:
            num, den = S[k] if k in S else (0.0, 0.0)
            bnum, bden = btS.get(k, (0.0, 0.0))
            base = out.get(_top(k), 0.0) if lvl == 1 else 0.0
            if lvl == 1:      # the backtest prior was summed at shift 0: move it to the sport level first
                bnum -= base * bden
            out[k] = base + (num + bnum) / (den + bden + lam)
    return {k: round(v, 4) for k, v in out.items() if abs(v) >= 0.002}


def shift_for(shifts, g):
    return shifts.get(g, shifts.get(_top(g), 0.0))


def _ll(p, y):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def _cluster_t(vals, clusters):
    n = len(vals)
    if n < 50:
        return None, None
    m = sum(vals) / n
    S = defaultdict(float)
    for v, c in zip(vals, clusters):
        S[c] += v - m
    k = len(S)
    if k < 6:
        return m, None
    se = math.sqrt(sum(s * s for s in S.values()) * k / (k - 1)) / n
    return m, se


def compute(data_dir, log=print):
    live, bt = _load(data_dir)
    if not live:
        return None
    btS = _bt_sums(bt)
    days = sorted({r["d"] for r in live})
    by_day = defaultdict(list)
    for r in live:
        by_day[r["d"]].append(r)
    gains = defaultdict(lambda: ([], []))
    mgains = defaultdict(lambda: ([], []))
    shifted = defaultdict(int)
    for d in days[1:]:
        sh = fit(live, btS, d)
        for r in by_day[d]:
            g = r["g"]
            k = _top(g)
            s = shift_for(sh, g)
            gain = _ll(r["f"], r["y"]) - _ll(_sg(_lg(r["f"]) + s), r["y"]) if s else 0.0
            gains[k][0].append(gain)
            gains[k][1].append(r.get("gid") or r["d"])
            shifted[k] += bool(s)
            mgains[g][0].append(gain)
            mgains[g][1].append(r.get("gid") or r["d"])
            shifted[g] += bool(s)
    ev, on = {}, set()
    for k, (vals, cl) in gains.items():
        m, se = _cluster_t(vals, cl)
        if m is None:
            continue
        t = None if not se else m / se
        # Nov 7 2026 lab: a sport scored only on days with no shift fit yet (UEL, one day of rows) had gains of pure float
        # rounding (~1e-17) whose t came out 2.6 and turned an untested shift on. Gains are now exactly 0 where no shift was
        # applied, and the gate needs MIN_SHIFTED walk-forward rows that actually carried a shift.
        ev[k] = {"n": len(vals), "shifted": shifted[k], "gain": round(m, 6), "se": None if se is None else round(se, 6),
                 "t": None if t is None else round(t, 2),
                 "on": bool(t is not None and t >= GATE_T and m > 0 and shifted[k] >= MIN_SHIFTED)}
        if ev[k]["on"]:
            on.add(k)
    evm, mon = {}, set()
    for g, (vals, cl) in mgains.items():
        if _top(g) in on:
            continue
        m, se = _cluster_t(vals, cl)
        if m is None or not se:
            continue
        nc = len(set(cl))
        t = m / se
        e = {"n": len(vals), "games": nc, "shifted": shifted[g], "gain": round(m, 6), "se": round(se, 6), "t": round(t, 2),
             "on": bool(t >= MARKET_T and m > 0 and nc >= MARKET_MIN_CLUS and shifted[g] >= MIN_SHIFTED)}
        if e["on"] or len(vals) >= 300:
            evm[g] = e
        if e["on"]:
            mon.add(g)
    today = (dt.datetime.utcnow() + dt.timedelta(days=1)).date().isoformat()
    full = fit(live, btS, today)
    applied = {k: v for k, v in full.items() if _top(k) in on or k in mon}
    res = {"at": dt.datetime.utcnow().isoformat() + "Z", "halfLife": HALF_LIFE, "shifts": applied, "fitted": full, "eval": ev,
           "evalMarket": evm}
    try:
        es = slope_eval(live)
    except Exception:
        es = None
    if es:
        res["evalSlope"] = es
        res["slope"] = {"line": es["b"]} if es["on"] else {}
        log(f"fairadj: game-line longshot slope b {es['b']} (walk-forward gain t {es['t']}, {'live' if es['on'] else 'not live'})")
    os.makedirs(os.path.join(data_dir, "calib"), exist_ok=True)
    json.dump(res, open(os.path.join(data_dir, "calib", "fairadj.json"), "w"), indent=0)
    log(f"fairadj: {len(applied)} shifts live in {len(on)} sport groups of {len(ev)} tested, {len(mon)} single markets")
    return res


def load_slope(data_dir):
    try:
        return json.load(open(os.path.join(data_dir, "calib", "fairadj.json"))).get("slope") or {}
    except Exception:
        return {}


def load(data_dir):
    try:
        return json.load(open(os.path.join(data_dir, "calib", "fairadj.json"))).get("shifts") or {}
    except Exception:
        return {}
